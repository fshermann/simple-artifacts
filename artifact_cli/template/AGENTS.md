# Dashboard contract

Edit `src/main.tsx` and `src/style.css` to build the app. Each `queries/<name>.sql` is one read-only query; its result is an array of objects in `snapshot.datasets.<name>`. Use unique column aliases. Keep `sample.json` in that shape for local preview. `artifact.json` sets the slug and interval in minutes (0 disables automatic refresh).

Run `artifact preview` here for hot reload. `artifact publish --json` type-checks, builds and publishes, returning `share_url`. Run `artifact --help` for commands. Credentials belong in the calling environment, never in project files. Build a self-contained index.html: bundle all scripts, styles and images. Published apps have no network access to APIs or CDNs; use the injected `#artifact-data` JSON, not fetch. An open dashboard shows one snapshot until reloaded.
