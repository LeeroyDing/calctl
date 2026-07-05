// calctl-bridge — EventKit helper for calctl.
//
// Usage: calctl-bridge <action>   (JSON payload on stdin)
// Prints {"ok": true, "data": ...} or {"ok": false, "error": "..."}.
//
// Actions: status, request-access, calendars, events, get, create,
//          update, delete, calendar-create, calendar-rename, calendar-delete
//
// Compile: swiftc -O -framework EventKit -framework AppKit \
//              -o calctl-bridge calctl-bridge.swift

import EventKit
import Foundation
#if canImport(AppKit)
import AppKit
#endif

// MARK: - IO helpers

func fail(_ message: String) -> Never {
    let obj: [String: Any] = ["ok": false, "error": message]
    if let data = try? JSONSerialization.data(withJSONObject: obj),
       let text = String(data: data, encoding: .utf8) {
        print(text)
    } else {
        print("{\"ok\":false,\"error\":\"unserializable error\"}")
    }
    exit(1)
}

func succeed(_ data: Any?) -> Never {
    var obj: [String: Any] = ["ok": true]
    obj["data"] = data ?? NSNull()
    guard let json = try? JSONSerialization.data(withJSONObject: obj, options: [.sortedKeys]),
          let text = String(data: json, encoding: .utf8) else {
        fail("failed to serialize result")
    }
    print(text)
    exit(0)
}

func readPayload() -> [String: Any] {
    let data = FileHandle.standardInput.readDataToEndOfFile()
    if data.isEmpty { return [:] }
    guard let obj = try? JSONSerialization.jsonObject(with: data),
          let dict = obj as? [String: Any] else {
        fail("stdin was not a JSON object")
    }
    return dict
}

// MARK: - Date handling
// The Python side sends naive local timestamps ("2026-07-10T14:00:00");
// we reply with ISO8601 including the local UTC offset.

let inFormatter: DateFormatter = {
    let f = DateFormatter()
    f.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
    f.timeZone = TimeZone.current
    f.locale = Locale(identifier: "en_US_POSIX")
    return f
}()

let outFormatter: ISO8601DateFormatter = {
    let f = ISO8601DateFormatter()
    f.formatOptions = [.withInternetDateTime]
    f.timeZone = TimeZone.current
    return f
}()

func parseDate(_ value: Any?, field: String) -> Date {
    guard let s = value as? String, let d = inFormatter.date(from: s) else {
        fail("missing or invalid date field '\(field)'")
    }
    return d
}

// MARK: - Access

let store = EKEventStore()

func authorizationLabel() -> String {
    let status = EKEventStore.authorizationStatus(for: .event)
    switch status {
    case .notDetermined: return "notDetermined"
    case .restricted: return "restricted"
    case .denied: return "denied"
    case .authorized: return "authorized"
    default:
        if #available(macOS 14.0, *) {
            if status == .fullAccess { return "fullAccess" }
            if status == .writeOnly { return "writeOnly" }
        }
        return "unknown"
    }
}

func requestAccess() -> Bool {
    let semaphore = DispatchSemaphore(value: 0)
    var granted = false
    let handler: (Bool, Error?) -> Void = { ok, _ in
        granted = ok
        semaphore.signal()
    }
    if #available(macOS 14.0, *) {
        store.requestFullAccessToEvents(completion: handler)
    } else {
        store.requestAccess(to: .event, completion: handler)
    }
    _ = semaphore.wait(timeout: .now() + 120)
    return granted
}

func ensureAccess() {
    let label = authorizationLabel()
    if label == "fullAccess" || label == "authorized" { return }
    if label == "notDetermined" {
        if requestAccess() { return }
    }
    fail("calendar access is '\(label)'. Run `calctl onboard`, or enable calctl's terminal in System Settings > Privacy & Security > Calendars.")
}

// MARK: - Serialization

func hexColor(_ calendar: EKCalendar) -> String? {
    guard let cg = calendar.cgColor,
          let rgb = cg.converted(to: CGColorSpace(name: CGColorSpace.sRGB)!,
                                 intent: .defaultIntent, options: nil),
          let c = rgb.components, c.count >= 3 else { return nil }
    return String(format: "#%02X%02X%02X",
                  Int(round(c[0] * 255)), Int(round(c[1] * 255)), Int(round(c[2] * 255)))
}

func serialize(calendar: EKCalendar) -> [String: Any] {
    return [
        "id": calendar.calendarIdentifier,
        "title": calendar.title,
        "source": calendar.source?.title ?? "",
        "editable": calendar.allowsContentModifications,
        "isDefault": calendar.calendarIdentifier == store.defaultCalendarForNewEvents?.calendarIdentifier,
        "color": hexColor(calendar) ?? NSNull(),
    ]
}

func recurrenceDescription(_ rule: EKRecurrenceRule) -> String {
    let freq: String
    switch rule.frequency {
    case .daily: freq = "day"
    case .weekly: freq = "week"
    case .monthly: freq = "month"
    case .yearly: freq = "year"
    @unknown default: freq = "period"
    }
    var text = rule.interval == 1 ? "every \(freq)" : "every \(rule.interval) \(freq)s"
    if let end = rule.recurrenceEnd {
        if let until = end.endDate {
            let df = DateFormatter()
            df.dateFormat = "yyyy-MM-dd"
            text += " until \(df.string(from: until))"
        } else if end.occurrenceCount > 0 {
            text += ", \(end.occurrenceCount) times"
        }
    }
    return text
}

func participantStatus(_ status: EKParticipantStatus) -> String {
    switch status {
    case .accepted: return "accepted"
    case .declined: return "declined"
    case .tentative: return "tentative"
    case .pending: return "pending"
    default: return "unknown"
    }
}

func serialize(event: EKEvent) -> [String: Any] {
    var out: [String: Any] = [
        "id": event.eventIdentifier ?? "",
        "title": event.title ?? "",
        "calendar": event.calendar?.title ?? "",
        "calendarId": event.calendar?.calendarIdentifier ?? "",
        "start": outFormatter.string(from: event.startDate),
        "end": outFormatter.string(from: event.endDate),
        "allDay": event.isAllDay,
        "hasRecurrence": event.hasRecurrenceRules,
    ]
    if let location = event.location, !location.isEmpty { out["location"] = location }
    if let notes = event.notes, !notes.isEmpty { out["notes"] = notes }
    if let url = event.url { out["url"] = url.absoluteString }
    if let rules = event.recurrenceRules, let rule = rules.first {
        out["recurrence"] = recurrenceDescription(rule)
    }
    switch event.status {
    case .confirmed: out["status"] = "confirmed"
    case .tentative: out["status"] = "tentative"
    case .canceled: out["status"] = "canceled"
    default: out["status"] = "none"
    }
    out["availability"] = event.availability == .free ? "free" : "busy"
    if let organizer = event.organizer {
        out["organizer"] = organizer.name ?? organizer.url.absoluteString
    }
    if let attendees = event.attendees, !attendees.isEmpty {
        out["attendees"] = attendees.map { a -> [String: Any] in
            [
                "name": a.name ?? a.url.absoluteString,
                "status": participantStatus(a.participantStatus),
            ]
        }
    }
    if let alarms = event.alarms, !alarms.isEmpty {
        out["alarms"] = alarms.map { Int(-$0.relativeOffset / 60) }
    }
    return out
}

// MARK: - Lookups

func findCalendars(payload: [String: Any]) -> [EKCalendar]? {
    guard let names = payload["calendars"] as? [String], !names.isEmpty else { return nil }
    let all = store.calendars(for: .event)
    var result: [EKCalendar] = []
    for name in names {
        let matches = all.filter { $0.title.compare(name, options: .caseInsensitive) == .orderedSame }
        if matches.isEmpty {
            fail("no calendar named '\(name)' (see `calctl calendars`)")
        }
        result.append(contentsOf: matches)
    }
    return result
}

func findCalendar(named name: String, writable: Bool) -> EKCalendar {
    let all = store.calendars(for: .event)
    let matches = all.filter { $0.title.compare(name, options: .caseInsensitive) == .orderedSame }
    guard let cal = matches.first else {
        fail("no calendar named '\(name)' (see `calctl calendars`)")
    }
    if writable && !cal.allowsContentModifications {
        fail("calendar '\(name)' is read-only")
    }
    return cal
}

func findEvent(payload: [String: Any]) -> EKEvent {
    guard let id = payload["id"] as? String, !id.isEmpty else {
        fail("missing event id")
    }
    guard let event = store.event(withIdentifier: id) else {
        fail("no event with identifier '\(id)' (it may have been deleted or moved)")
    }
    return event
}

// MARK: - Mutation helpers

func applyRecurrence(_ event: EKEvent, _ spec: [String: Any]) {
    let freq: EKRecurrenceFrequency
    switch spec["freq"] as? String ?? "" {
    case "daily": freq = .daily
    case "weekly": freq = .weekly
    case "monthly": freq = .monthly
    case "yearly": freq = .yearly
    default: fail("recurrence freq must be daily, weekly, monthly, or yearly")
    }
    let interval = max(1, spec["interval"] as? Int ?? 1)
    var end: EKRecurrenceEnd? = nil
    if let count = spec["count"] as? Int, count > 0 {
        end = EKRecurrenceEnd(occurrenceCount: count)
    } else if let untilStr = spec["until"] as? String, let until = inFormatter.date(from: untilStr) {
        end = EKRecurrenceEnd(end: until)
    }
    event.recurrenceRules = [EKRecurrenceRule(recurrenceWith: freq, interval: interval, end: end)]
}

func applyAlarms(_ event: EKEvent, _ minutes: [Int]) {
    event.alarms = minutes.map { EKAlarm(relativeOffset: TimeInterval(-$0 * 60)) }
}

func setDates(_ event: EKEvent, start: Date, end rawEnd: Date, allDay: Bool) {
    var end = rawEnd
    if allDay {
        // EventKit expects the end of an all-day event to fall on its last
        // day, not on the following midnight.
        if end > start, end == Calendar.current.startOfDay(for: end) {
            end = end.addingTimeInterval(-1)
        }
    }
    if end <= start { fail("event end must be after its start") }
    event.startDate = start
    event.endDate = end
    event.isAllDay = allDay
}

func saveSpan(_ payload: [String: Any]) -> EKSpan {
    return (payload["span"] as? String) == "future" ? .futureEvents : .thisEvent
}

// MARK: - Actions

func actionStatus() -> Never {
    let version = ProcessInfo.processInfo.operatingSystemVersion
    succeed([
        "authorization": authorizationLabel(),
        "macos": "\(version.majorVersion).\(version.minorVersion)",
        "bridge": "calctl-bridge 0.1.0",
    ])
}

func actionRequestAccess() -> Never {
    let label = authorizationLabel()
    if label == "fullAccess" || label == "authorized" {
        succeed(["granted": true, "authorization": label])
    }
    let granted = requestAccess()
    succeed(["granted": granted, "authorization": authorizationLabel()])
}

func actionCalendars() -> Never {
    ensureAccess()
    let cals = store.calendars(for: .event)
        .sorted { ($0.source?.title ?? "", $0.title) < ($1.source?.title ?? "", $1.title) }
    succeed(cals.map { serialize(calendar: $0) })
}

func actionEvents(_ payload: [String: Any]) -> Never {
    ensureAccess()
    let start = parseDate(payload["start"], field: "start")
    let end = parseDate(payload["end"], field: "end")
    let calendars = findCalendars(payload: payload)
    let predicate = store.predicateForEvents(withStart: start, end: end, calendars: calendars)
    let events = store.events(matching: predicate)
        .sorted { $0.compareStartDate(with: $1) == .orderedAscending }
    succeed(events.map { serialize(event: $0) })
}

func actionGet(_ payload: [String: Any]) -> Never {
    ensureAccess()
    succeed(serialize(event: findEvent(payload: payload)))
}

func actionCreate(_ payload: [String: Any]) -> Never {
    ensureAccess()
    let event = EKEvent(eventStore: store)
    guard let title = payload["title"] as? String, !title.isEmpty else {
        fail("missing event title")
    }
    event.title = title
    if let name = payload["calendar"] as? String, !name.isEmpty {
        event.calendar = findCalendar(named: name, writable: true)
    } else if let def = store.defaultCalendarForNewEvents {
        event.calendar = def
    } else {
        fail("no default calendar; pass -c/--calendar or run `calctl onboard`")
    }
    let allDay = payload["allDay"] as? Bool ?? false
    setDates(event,
             start: parseDate(payload["start"], field: "start"),
             end: parseDate(payload["end"], field: "end"),
             allDay: allDay)
    if let location = payload["location"] as? String { event.location = location }
    if let notes = payload["notes"] as? String { event.notes = notes }
    if let urlStr = payload["url"] as? String, let url = URL(string: urlStr) { event.url = url }
    if let alarms = payload["alarms"] as? [Int] { applyAlarms(event, alarms) }
    if let rec = payload["recurrence"] as? [String: Any] { applyRecurrence(event, rec) }
    do {
        try store.save(event, span: .thisEvent, commit: true)
    } catch {
        fail("failed to save event: \(error.localizedDescription)")
    }
    succeed(serialize(event: event))
}

func actionUpdate(_ payload: [String: Any]) -> Never {
    ensureAccess()
    let event = findEvent(payload: payload)
    guard let fields = payload["fields"] as? [String: Any], !fields.isEmpty else {
        fail("missing fields to update")
    }
    for (key, raw) in fields {
        let isNull = raw is NSNull
        switch key {
        case "title":
            if let v = raw as? String, !v.isEmpty { event.title = v }
        case "location":
            event.location = isNull ? nil : raw as? String
        case "notes":
            event.notes = isNull ? nil : raw as? String
        case "url":
            if isNull { event.url = nil }
            else if let s = raw as? String, let u = URL(string: s) { event.url = u }
        case "calendar":
            if let name = raw as? String {
                event.calendar = findCalendar(named: name, writable: true)
            }
        case "alarms":
            applyAlarms(event, (raw as? [Int]) ?? [])
        case "start", "end":
            continue // handled together below
        case "allDay":
            continue
        default:
            fail("unknown field '\(key)'")
        }
    }
    if fields["start"] != nil || fields["end"] != nil {
        let start = fields["start"] != nil
            ? parseDate(fields["start"], field: "start") : event.startDate!
        let end = fields["end"] != nil
            ? parseDate(fields["end"], field: "end") : event.endDate!
        let allDay = fields["allDay"] as? Bool ?? event.isAllDay
        setDates(event, start: start, end: end, allDay: allDay)
    }
    do {
        try store.save(event, span: saveSpan(payload), commit: true)
    } catch {
        fail("failed to update event: \(error.localizedDescription)")
    }
    succeed(serialize(event: event))
}

func actionDelete(_ payload: [String: Any]) -> Never {
    ensureAccess()
    let event = findEvent(payload: payload)
    do {
        try store.remove(event, span: saveSpan(payload), commit: true)
    } catch {
        fail("failed to delete event: \(error.localizedDescription)")
    }
    succeed(["deleted": true])
}

func actionCalendarCreate(_ payload: [String: Any]) -> Never {
    ensureAccess()
    guard let title = payload["title"] as? String, !title.isEmpty else {
        fail("missing calendar title")
    }
    let calendar = EKCalendar(for: .event, eventStore: store)
    calendar.title = title

    var source: EKSource? = nil
    if let name = payload["source"] as? String, !name.isEmpty {
        source = store.sources.first { $0.title.compare(name, options: .caseInsensitive) == .orderedSame }
        if source == nil { fail("no account named '\(name)'") }
    } else {
        source = store.defaultCalendarForNewEvents?.source
            ?? store.sources.first { $0.sourceType == .calDAV }
            ?? store.sources.first { $0.sourceType == .local }
    }
    guard let src = source else { fail("no calendar account available") }
    calendar.source = src

    if let hex = payload["color"] as? String {
        var value: UInt64 = 0
        let cleaned = hex.hasPrefix("#") ? String(hex.dropFirst()) : hex
        if cleaned.count == 6, Scanner(string: cleaned).scanHexInt64(&value) {
            calendar.cgColor = CGColor(
                red: CGFloat((value >> 16) & 0xFF) / 255.0,
                green: CGFloat((value >> 8) & 0xFF) / 255.0,
                blue: CGFloat(value & 0xFF) / 255.0,
                alpha: 1.0)
        } else {
            fail("color must look like #34C759")
        }
    }
    do {
        try store.saveCalendar(calendar, commit: true)
    } catch {
        fail("failed to create calendar: \(error.localizedDescription)")
    }
    succeed(serialize(calendar: calendar))
}

func actionCalendarRename(_ payload: [String: Any]) -> Never {
    ensureAccess()
    guard let title = payload["title"] as? String,
          let newTitle = payload["newTitle"] as? String, !newTitle.isEmpty else {
        fail("missing calendar title or new title")
    }
    let calendar = findCalendar(named: title, writable: false)
    if !calendar.allowsContentModifications {
        fail("calendar '\(title)' is read-only")
    }
    calendar.title = newTitle
    do {
        try store.saveCalendar(calendar, commit: true)
    } catch {
        fail("failed to rename calendar: \(error.localizedDescription)")
    }
    succeed(serialize(calendar: calendar))
}

func actionCalendarDelete(_ payload: [String: Any]) -> Never {
    ensureAccess()
    guard let title = payload["title"] as? String else { fail("missing calendar title") }
    let calendar = findCalendar(named: title, writable: false)
    do {
        try store.removeCalendar(calendar, commit: true)
    } catch {
        fail("failed to delete calendar: \(error.localizedDescription)")
    }
    succeed(["deleted": true])
}

// MARK: - Main

let arguments = CommandLine.arguments
guard arguments.count >= 2 else {
    fail("usage: calctl-bridge <action>  (JSON payload on stdin)")
}
let action = arguments[1]
let payload = readPayload()

switch action {
case "status": actionStatus()
case "request-access": actionRequestAccess()
case "calendars": actionCalendars()
case "events": actionEvents(payload)
case "get": actionGet(payload)
case "create": actionCreate(payload)
case "update": actionUpdate(payload)
case "delete": actionDelete(payload)
case "calendar-create": actionCalendarCreate(payload)
case "calendar-rename": actionCalendarRename(payload)
case "calendar-delete": actionCalendarDelete(payload)
default: fail("unknown action '\(action)'")
}
