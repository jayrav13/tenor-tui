# #86 Settings screen validation and early exits

Part of the #81 testing campaign. Test-only.

`tests/test_settings_validation.py`, against a host app that records what the screen dismisses with,
using a tmp config path:
- **Validation:** int and float fields reject `0`, negatives and non-numbers (and ints reject
  `1.5`). The status line names the key and type, and the edit is cancelled. Valid floats are
  accepted. Editing back to the original clears `modified`. Text fields accept anything.
- **Display:** Tradier API key masking (long, short, unset); an unknown config key; an unknown
  provider cycling to the first known one.
- **Guards:**
  - while editing, j/k/:/, and the actions are blocked;
  - in command mode, navigation, edit and close are blocked;
  - an out-of-range cursor is handled;
  - row cancel/confirm when not editing are no-ops;
  - the edit input already being gone is tolerated;
  - `on_key` swallowing is driven directly. The focused `Input` normally eats printable keys
    first, so the guard only matters if focus leaves it.
- **Commands:** unknown, empty, `:w` then `:q` returning the saved config, the provider-change
  notice, and `:wq` building a full Tradier `AppConfig` and writing only the changed key.
- **Helpers:** `_get_row_value` for a missing key; `_coerce_value` for every type; mounting with no
  options; the cursor at the last row.

Not changed (behaviour questions, not test gaps): a risk-free rate of `0` is rejected as
"not positive", and `tight > moderate` spread thresholds aren't cross-validated.
