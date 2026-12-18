
## iOS pack
- Don't run xcodebuild, Simulator install/launch, Fastlane or signing tools unless the user asks; never run Fastlane setup/release lanes as diagnostics (signing recovery can revoke certificates).
- "Needed on iOS?": Android or web behavior is not proof; check the iOS source and the config it reads.
- Gate risky changes with a server/remote flag or an app/OS version check so older builds keep today's behavior.
- Build failures: save the log, `ws digest <log>`, then read only the cited lines. Runbooks: [[Runbooks/iOS build triage]], [[Runbooks/iOS Simulator debugging]], [[Runbooks/App Store review replies]].
- Swift LSP on an Xcode project: run `xcode-build-server config -project <X>.xcodeproj -scheme <S>` (or `-workspace <W>.xcworkspace -scheme <S>`) in the project root, then build once so the index exists. A SwiftPM package needs no binding. `buildServer.json` holds absolute paths: add it to `.gitignore`.
- External agent access to Xcode: allow it in Xcode > Settings > Intelligence, then `claude mcp add --transport stdio xcode -- xcrun mcpbridge` with the project open in Xcode (https://developer.apple.com/documentation/xcode/giving-external-agents-access-to-xcode).
- `xcrun agent skills export` exports Xcode's built-in agent skills (https://developer.apple.com/documentation/xcode/extending-and-customizing-agents).
