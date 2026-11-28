# Attribution and Verification Notes

Verification baseline: `iPhoneOS 27.2 SDK` (`Xcode 27.2`, Build `27B52`), verified directly on `2026-11-28` by inspecting public `.swiftinterface` files under the local Xcode SDK and platform developer frameworks alongside primary Apple Developer Documentation.

This skill was rebuilt from an initial App Intents starter skill and `iPhoneOS 26.5` SDK verification brief generated for Kyle Hughes specifically for this repository, then updated against live `Xcode 27.2` SDK inspection. It is published under this repository's MIT License (see `LICENSE` at the repository root). The historical `iPhoneOS 26.5` tables in `references/sdk-availability-and-verification.md` from that initial brief are retained strictly as compatibility context for projects still targeting older SDK lanes.

## Primary Apple sources represented

- Apple Developer Documentation: App Intents framework.
- Apple Developer Documentation and `AppIntents.swiftinterface`: `AppEntity`, `AppIntent`, `AppShortcutsProvider`, `EntityQuery`, `EntityStringQuery`, `EnumerableEntityQuery`, `EntityPropertyQuery`, `IndexedEntity`, `OpenIntent`, `SnippetIntent`, `ProgressReportingIntent`, `DeprecatedAppIntent`, `IntentDeprecation`, `PredictableIntent`, `AppIntentsPackage`, `ValueRepresentation`, `IntentValueRepresentation`, `CancellableIntent`, `LongRunningIntent`, `ExecutionTargets`, `RelevantEntities`, `EntityCollection`, `SyncableEntity`, `SyncableEntityIdentifier`, CoreSpotlight App Entity indexing, and `Transferable` integration.
- Apple Developer Documentation and `_AppIntents_UIKit.swiftinterface`: `UISceneAppIntent`, `performNavigation(forScene:)`, `AppIntentSceneDelegate`, `scene(_:willPerformAppIntent:)`, `SiriTipUIView`, `ShortcutsUIButton`, `UIScene.ConnectionOptions.appIntent`, `UITableViewAppIntentsDataSource`, `UICollectionViewAppIntentsDataSource`, `AppEntityUIElement`, `UIView.appEntityUIElementProvider`, `UIView.appEntityIdentifier`, and `AppEntityAnnotatable`.
- Apple Developer Documentation: `UIScene.activationConditions`, `UISceneActivationConditions`, `canActivateForTargetContentIdentifierPredicate`, and `prefersToActivateForTargetContentIdentifierPredicate`.
- Apple Developer Documentation and SDK interfaces: `SemanticContentDescriptor` in `VisualIntelligence`; `GeoToolbox` and `PlaceDescriptor`; `_GeoToolbox_AppIntents` overlay.
- Apple WWDC 2025/2026 App Intents, App Schemas, UIKit modernization, Spotlight/Shortcuts, snippets, Visual Intelligence, and Siri sessions, used as design context and subordinated to the selected SDK’s public interfaces.
- Matthew Cassinelli, [Teach Siri AI to Share Structured Types Without Known Formats Across Apps with ValueRepresentation](https://matthewcassinelli.com/valuerepresentation-siri-ai-structured-types-without-known-formats-share-across-apps/), July 1, 2026, cited as conceptual background for structured-value transfer.

## Live iPhoneOS 27.2 SDK verification notes (`2026-11-28`)

- **Present in `iPhoneOS 27.2 SDK` public `.swiftinterface` files:** `ValueRepresentation` / `IntentValueRepresentation` (`iOS 26.4+`), `CancellableIntent` (`iOS 26.4+`), `LongRunningIntent` (`iOS 27.0+`), `ExecutionTargets`, `RelevantEntities`, AppIntents `EntityCollection`, `SyncableEntity` (`iOS 27.0+`), `SyncableEntityIdentifier`, `UNMutableNotificationContent.appEntityIdentifiers` (`iOS 27.0+`, in `_UserNotifications_AppIntents`), `UITableViewAppIntentsDataSource` (`iOS 18.4+`), `UICollectionViewAppIntentsDataSource`, `AppEntityUIElement` (`iOS 18.4+`), `UIView.appEntityUIElementProvider` (`iOS 18.4+`), and `UIView.appEntityIdentifier` (`iOS 18.4+`; `AppEntityAnnotatable` `iOS 18.2+`).
- **Present in Xcode 27.2 platform developer frameworks (test targets):** `AppIntentsTesting` (`iOS 27.0+`, at `Platforms/iPhoneOS.platform/Developer/Library/Frameworks/AppIntentsTesting.framework`).
- **Verified `AssistantSchemas` domains in `iPhoneOS 27.2 SDK` (15):** `assistant`, `books`, `browser`, `camera`, `files`, `journal`, `mail`, `photos`, `presentation`, `reader`, `spreadsheet`, `system`, `visualIntelligence`, `whiteboard`, and `wordProcessor`.
- **Verified `AppSchema` domains in `iPhoneOS 27.2 SDK` (23, used by `@AppIntent(schema:)`, `@AppEntity(schema:)`, `@AppEnum(schema:)`):** the 15 domains above plus 8 new at `anyAppleOS 27.0`: `audio`, `calendar`, `clock`, `maps`, `messages`, `notes`, `phone`, and `reminders`.

## Version notes

App Intents and App Schemas evolve quickly across Xcode and OS releases. The selected Xcode SDK, Swift interfaces, Apple documentation for that SDK, and compiler diagnostics are the final source of truth before shipping.

Runtime availability and compile-time visibility are different. If a symbol is absent from the selected SDK, `@available` does not make source code using that symbol compile.
