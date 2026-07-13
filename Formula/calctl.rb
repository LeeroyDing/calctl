# Homebrew formula for calctl. This repo doubles as its own tap:
#
#   brew tap leeroyding/calctl https://github.com/LeeroyDing/calctl.git
#   brew install --HEAD leeroyding/calctl/calctl
#
# Until the first tagged release only --HEAD installs are available;
# scripts/release.sh fills in the stable url/sha256 block below.
class Calctl < Formula
  desc "Control Apple Calendar from the command line"
  homepage "https://github.com/LeeroyDing/calctl"
  # --- stable release (managed by scripts/release.sh) ---
  # --- end stable release ---
  head "https://github.com/LeeroyDing/calctl.git", branch: "main"

  depends_on :macos

  def install
    # Python modules, CLI entry point, and the compiled EventKit bridge
    # all live together in libexec; the CLI finds its bridge next to its
    # own modules, so no environment variables are needed.
    libexec.install "calctl", "calctl_runtime.py", "calctl_dates.py",
                    "calctl_serialization.py", "calctl_ics.py"

    system "swiftc", "-O",
           "-framework", "EventKit",
           "-framework", "AppKit",
           "-o", libexec/"calctl-bridge",
           "calctl-bridge.swift"

    (bin/"calctl").write <<~SHIM
      #!/bin/bash
      exec /usr/bin/env python3 "#{libexec}/calctl" "$@"
    SHIM

    bash_completion.install "completions/calctl.bash" => "calctl"
    zsh_completion.install "completions/_calctl"
  end

  def caveats
    <<~EOS
      First run: `calctl onboard` requests Calendar access and lets you
      pick a default calendar. macOS grants the permission to the app
      that runs calctl (your terminal), via System Settings > Privacy &
      Security > Calendars.

      calctl uses the python3 that ships with the Xcode command line
      tools; no Python packages are installed.
    EOS
  end

  test do
    assert_match "calctl", shell_output("#{bin}/calctl --version")
    # Date parsing works without Calendar access or the bridge.
    system "/usr/bin/env", "python3", "-c", <<~PY
      import sys
      sys.path.insert(0, "#{libexec}")
      from calctl_dates import parse_when
      assert parse_when("tomorrow 3pm")[1] is True
    PY
  end
end
