# Keybindings

A complete reference. Most keys are global; modal bindings only apply when
that modal is open.

## Global

| Key | Action |
|---|---|
| <kbd>/</kbd> or <kbd>s</kbd> | Focus the search bar |
| <kbd>Enter</kbd> | Submit (in search bar) |
| <kbd>Esc</kbd> | Close modal / unfocus |
| <kbd>q</kbd> | Quit |
| <kbd>r</kbd> or <kbd>Ctrl+R</kbd> | Refresh the quote and current chain (keeps the selected expiry) |
| <kbd>Ctrl+P</kbd> | Pause / resume auto-refresh |
| <kbd>?</kbd> | Open help overlay |
| <kbd>:</kbd> | Open command palette |
| <kbd>,</kbd> | Open settings |

## Options chain navigation

| Key | Action |
|---|---|
| <kbd>j</kbd> / <kbd>k</kbd> | Cursor down / up (vim style) |
| <kbd>g</kbd> / <kbd>G</kbd> | Jump to first / last row |
| <kbd>h</kbd> / <kbd>l</kbd> | Focus previous / next widget |

## Watchlists

| Key | Action |
|---|---|
| <kbd>w</kbd> | Add current symbol to a watchlist (opens picker) |
| <kbd>W</kbd> | Open the watchlist manager (create / rename / delete lists) |
| <kbd>b</kbd> | Back to the watchlist panel (also `:watchlist` / `:wl`) |
| <kbd>d</kbd> | Delete focused symbol from its list |
| <kbd>S</kbd> | Sort focused list (cycles symbol / price / change / volume) |

## Settings

| Key | Action |
|---|---|
| <kbd>j</kbd> / <kbd>k</kbd> | Move between settings |
| <kbd>Enter</kbd> | Edit / toggle / cycle the focused setting |
| <kbd>Esc</kbd> | Cancel an inline edit or the command bar; otherwise close settings (warns if there are unsaved changes) |
| <kbd>,</kbd> | Close settings (warns if there are unsaved changes) |
| <kbd>:</kbd>`w` / <kbd>:</kbd>`wq` | Save / save and close |
| <kbd>:</kbd>`q` / <kbd>:</kbd>`q!` | Close (warns if unsaved) / close discarding changes |

!!! note
    Bindings are subject to change between minor versions. Press <kbd>?</kbd>
    inside the app for the authoritative reference at any moment.
