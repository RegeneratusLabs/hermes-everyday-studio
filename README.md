# hermes-everyday-studio

A design studio for Hermes Agent: a Studio page in the desktop app, and the
`studio` design skill that fills it.

This is the Hermes port of [dsh-everyday-studio](https://github.com/RegeneratusLabs/dsh-everyday-studio),
the DeepSeek Harness plugin. Same four views, same library-file discipline, same
skill — rebuilt against the Hermes plugin SDK and the Hermes backend.

## The page

Four views in one page:

- **Home** — the guided brief composer: one sentence ("Create me a poster
  about …") standing in front of nine pinned sample sheets. Quick starts open
  the same review sheet the composer does.
- **Works** — the works library: every delivered design with its type, theme
  and path, an in-place HTML preview, PNG or PDF export, and "make one like
  this".
- **Templates** — finished kinds of work (poster, social set, landing page,
  deck, motion loop, infographic) and three workflows that turn one brief into
  several pieces in one theme, each with a one-click start.
- **Brand** — the brand kit: a name, role-tagged colors, fonts, tone and an
  optional logo. Text/ground pairs are checked against WCAG AA while you edit,
  and a kit that cannot be read is refused by the backend rather than saved.

## The skill

`studio` is the design method behind the page: three directions first, then
high-fidelity HTML for prototypes, decks, motion, infographics and critique. Its
references, scripts and specimen library ship whole in `skills/studio/`, and the
model picks it up as the `studio` skill.

Every new brief starts with first drafts of three distinct directions — no
exemption, even when a style or brand is already specified — and execution
begins only after you pick one (or mix them). The page does not try to replace
that loop: the composer writes a prompt, not a form submission, and the
conversation is where the directions, the critique and the revisions happen.
What the page adds is the record — at delivery time the model registers the
finished file with the `studio_library` tool, and the page re-reads the library
when it regains focus, so a work delivered in chat appears without a restart.

## Install

    hermes plugins install RegeneratusLabs/hermes-everyday-studio --enable

Or, from a checkout:

    hermes plugins validate . --install-deps
    hermes plugins enable everyday-studio

Restart the app. A **Studio** entry appears in the sidebar, `Open Studio` in the
command palette, and a Studio count in the status bar. To run the desktop page
from a checkout, build it once:

    hermes desktop-plugin build everyday-studio

PNG and PDF exports render the delivered HTML through the Chromium headless
shell that Playwright already downloaded (or a system Chromium). The plugin
looks for `chrome-headless-shell` / `chromium` under `~/.cache/ms-playwright`,
then falls back to `chromium`, `google-chrome` and friends on `PATH`. If your
browser lives somewhere else, set `STUDIO_CHROME` to the binary's path.

## Where data lives

Everything the plugin keeps is under `$HERMES_HOME/studio/`:

    library.json   the works library: one row per delivered design
    brand.json     the saved brand kit
    thumbs/        optional thumbnails
    exports/       transient export output

Delivered artifacts are never copied or moved: the library stores their paths,
and preview and export resolve a path from the library row, never from the
request. The studio skill's own taste notes and look ledger live in its local
state directory (`~/.studio-home/`, or `$STUDIO_HOME` when set).

## Differences from the DSH original

Two, both because Hermes has no prefilled composer:

- A drafted brief opens a **review sheet** — the prompt in an editable box, and
  nothing reaches the model until you press *Start in chat*. The DSH version
  parked the same words in the composer; the promise ("you read it before it
  sends") is kept, with one extra click.
- Images, previews and binary exports travel as JSON over the plugin's own REST
  door, so a remote session sees the same sheets and downloads as a local one.
  A relative `/api` URL on an `<img>` would resolve against the renderer's
  origin and fail remotely.

## License

MIT — see [LICENSE](LICENSE). The studio skill is a fork of
[huashu-design 3.3.0](https://github.com/alchaincyf/huashu-design) by 花叔
(Alchain), whose copyright and permission notice the license carries; see
[NOTICE](NOTICE) for what this fork changed.
