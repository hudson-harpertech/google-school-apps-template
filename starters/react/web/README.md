# The front end

React, TypeScript, Tailwind CSS and [shadcn/ui](https://ui.shadcn.com)
components, built into `../app/static/dist` (one script, one stylesheet and
the font files). The server (`app/api.py`) decides who may do what; the
front end only shows it.

## Running it on your computer

You need Python and Node 20 or newer.

```
cd web && npm ci --ignore-scripts && npm run build && cd ..
SIGN_IN=dev DEV_USER=owner@school.org STORE=memory DEMO=1 flask --app main run
```

Then open http://localhost:5000. For changes to show as you save, run
`npm run watch` in `web/` at the same time. `DEMO=1` fills the app with the
made-up data in `app/demo.py`.

Before a pull request: `npm run check && npm run build` here, the tests
(`python -m pytest -q tests`), and the quality check
(`python -m pytest -q quality`), then look at its screenshots.

## Where things are

- `src/App.tsx` the frame (name, pages, who's signed in); add a page to `PAGES`
- `src/pages/` one file per screen
- `src/components/ui/` shadcn components: button, inputs, badge, card,
  menus, popovers, tooltips, tabs, tick boxes, switches, and `dialog.tsx`
- `src/components/toast.tsx` little messages, and the ask-first dialog
- `src/styles/tailwind.css` colours (light, then dark) and base styles:
  change the colours here to give the app its own look
- `src/api.ts` every call to the server · `src/router.tsx` page addresses
- `src/types.ts` what the server sends (keep in step with `app/api.py`)

## Rules

`tests/test_web.py` checks most of these on every build.

- **The server decides.** Hiding a button is only for looks; the server
  refuses the change anyway, and the API's tests check it.
- **Text stays text.** React escapes everything it shows. Never use
  `dangerouslySetInnerHTML` or `innerHTML`.
- **Nothing from elsewhere.** The app's security headers allow only its own
  files: no outside scripts, fonts, images or calls, and no inline `<script>`
  or `<style>`. Use Tailwind classes; React's `style={{...}}` prop is fine.
- **Nothing may add a `<style>` tag while running.** That rules out Radix's
  Dialog, Select and ScrollArea, Radix's modal menus, and toast libraries
  like Sonner. Use `components/ui/dialog.tsx` (the browser's own `<dialog>`),
  `NativeSelect`, menus with `modal={false}`, and `components/toast.tsx`.
- **Nothing kept in the browser.** No localStorage or cookies; the server holds
  everything.
- **Few packages.** Each runs with the app's access. The list, with why each
  is there, is in `tests/test_web.py`; each is at one exact version with its
  fingerprint in `package-lock.json`, installed with `npm ci --ignore-scripts`.
  Adding one needs IT's approval. To add a shadcn component, copy its source
  into `components/ui/` and fit it to these rules; don't run shadcn's
  command-line tool.
- **Everyone can use it.** Everything works with a keyboard and a screen
  reader, reads well on a phone, and has enough contrast in light and dark.
