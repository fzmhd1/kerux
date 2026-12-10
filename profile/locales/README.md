# Chat-text overrides

`kerux apply-profile` generates `<data dir>/locales/<lang>.yaml`, a *partial* overlay the engine merges over its
bundled catalog, so every chat-facing string ("Kerux is working", the status and help headers, the approval
prompt, …) names the bot. The generator is `lib/brand_locale.py`; it is re-run against the installed engine on
every apply, so it never goes stale.

Put your own wording here as `<lang>.yaml` (nested or flat dotted keys). It is merged **on top** of the
generated text. Keys are the engine's catalog keys — see its `locales/en.yaml` for the full list, or the
generated file for the ones Kerux already changes. Example:

```yaml
gateway:
  help:
    header: "📖 **Team bot — commands**\n"
  progress:
    task_card_title: "On it…"
```

Do not edit `<data dir>/locales/*.yaml` directly: it carries a DO-NOT-EDIT header and is regenerated.
Terminal-only text (the engine's CLI/TUI) is deliberately left alone — operators run `hermes` on the host.
