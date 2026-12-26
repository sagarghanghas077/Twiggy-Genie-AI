# Data model: Voice ordering

No server data changes. Page-session state only (lost on reload, never sent to the server):

| State | Where | Values | Default |
|-------|-------|--------|---------|
| `speakerOn` | `App` | true / false | false (FR-006) |
| `voiceLang` | `Chat` | `"en-IN"` / `"hi-IN"` | `"en-IN"` (FR-003) |
| `listening` | `useSpeech` | true / false | false |
| `voiceNote` | `Chat` | short text or empty | empty (shown after a recognition error, FR-009) |

Support flags from `useSpeech()`: `canListen` (a recognition constructor exists), `canSpeak`
(`speechSynthesis` exists). Each control renders only when its flag is true.

Listening: idle → (mic tap) listening → (result, end, error, or tap again) idle.
