# Tunnelless logo

Vector silhouette (traced from the original black PNG), transparent background, same path in
every file:

| File | Color | Use |
|---|---|---|
| `logo.svg` | wine red `#9b1f35` (GUI accent) | GUI on the light theme, browser tab icon (favicon) |
| `logo-dark.svg` | brighter wine red `#c22a45` | GUI on the dark theme (`#9b1f35` has little contrast on `#17171a`) |
| `logo-white.svg` | white | README on GitHub dark mode |
| `logo-black.svg` | black (original) | README on GitHub light mode, documents |

The GUI uses them without touching code: header (22 px high, left of the name), login page
(40 px, above the form) and favicon. They are served at `/assets/<file>` without login (the
login page needs them). To change one, replace the file and run `nssm restart tunnelless-gui`.
