"""One-shot transform: DSH client.js -> Hermes desktop/plugin.js.

Run once from the repo root. Kept in the repo as the record of what the port
changed; re-running it after hand edits would clobber them.
"""

import sys
from pathlib import Path

SRC = Path.home() / "projects" / "dsh-everyday-studio" / "client.js"
OUT = Path.home() / "projects" / "hermes-everyday-studio" / "desktop" / "plugin.js"

HEAD = '''/**
 * Everyday Studio — the desktop page for the `studio` design skill.
 *
 * Ported from the DeepSeek Harness plugin (dsh-everyday-studio) to the Hermes
 * desktop SDK. Four views over one studio:
 *
 *  - Home — the brief composer: nine pinned sample sheets as a wall, the
 *    sentence composer standing in it, quick starts, and the most recent works.
 *  - Works — the library the backend keeps, as a thumbnail grid: a preview of
 *    the delivered HTML, PNG/PDF export, and "make one like this".
 *  - Templates — six kinds of finished work plus three multi-output workflows,
 *    each a pinned specimen and a prompt builder.
 *  - Brand — the saved kit: name, role-tagged colours, fonts, tone, logo, with
 *    WCAG AA checked live while you edit and again by the backend on save.
 *
 * Two doors differ from the DSH original, both because Hermes has no prefilled
 * composer: a drafted brief opens a review sheet (the words in an editable box)
 * and nothing reaches the model until Start in chat is pressed; and images plus
 * binary exports come back as JSON through `ctx.rest`, so a remote session sees
 * the same works, sheets and downloads as a local one.
 */

import * as React from 'react'

import { PALETTE_AREA, ROUTES_AREA, SIDEBAR_NAV_AREA, STATUSBAR_AREAS, host } from '@hermes/plugin-sdk'

const ID = 'everyday-studio'
const ROUTE = '/studio'
const BASE = `/api/plugins/${ID}`
const BUILD = 'studio-1'

// --- the api door ---------------------------------------------------------------------------

/** Which door this page reached the backend through — surfaced only in an error line. */
const transport = { used: 'none' }

let PLUGIN_CTX = null

/** The plugin SDK's own REST door: carries the connection, auth and profile, so it works in a
 *  remote session where a bare relative fetch has nowhere to land. */
async function rest(path, opts = {}) {
  const suffix = path.startsWith('/') ? path : `/${path}`
  const sdk = PLUGIN_CTX && typeof PLUGIN_CTX.rest === 'function' ? PLUGIN_CTX.rest.bind(PLUGIN_CTX) : null

  if (sdk) {
    transport.used = 'ctx.rest'
    const payload = await sdk(suffix, { method: opts.method || 'GET', body: opts.body })

    if (payload && payload.ok === false) {
      throw new Error(payload.error || 'request failed')
    }

    return payload || {}
  }

  transport.used = 'fetch'
  const response = await fetch(BASE + suffix, {
    method: opts.method || 'GET',
    headers: opts.body ? { 'Content-Type': 'application/json' } : undefined,
    body: opts.body ? JSON.stringify(opts.body) : undefined
  })

  let payload = null

  try {
    payload = await response.json()
  } catch {
    payload = null
  }

  if (!response.ok || (payload && payload.ok === false)) {
    throw new Error((payload && payload.error) || `${response.status} ${response.statusText}`)
  }

  return payload || {}
}

// --- response shim --------------------------------------------------------------------------

/** base64 -> Blob, for the PNG/PDF export answer. */
function base64ToBlob(payload) {
  const binary = typeof atob === 'function' ? atob(payload.data || '') : ''
  const bytes = new Uint8Array(binary.length)

  for (let index = 0; index < binary.length; index += 1) {
    bytes[index] = binary.charCodeAt(index)
  }

  return new Blob([bytes], { type: payload.mime || 'application/octet-stream' })
}

/** A transport error, shaped like a Response so the brand/export/preview helpers read it. */
function failedResponse(message, status = 0) {
  const payload = { ok: false, error: message }

  return {
    ok: false,
    status,
    headers: { get: () => null },
    json: async () => payload,
    text: async () => message,
    blob: async () => new Blob([])
  }
}

/** The JSON route answers, wearing the Response the DSH helpers already read. */
function jsonResponse(payload) {
  const failed = !payload || payload.ok === false
  const filename = payload && payload.filename ? String(payload.filename) : ''

  return {
    ok: !failed,
    status: failed ? 400 : 200,
    headers: {
      get: name =>
        filename && String(name).toLowerCase() === 'content-disposition'
          ? `attachment; filename="${filename}"`
          : null
    },
    json: async () => payload || {},
    text: async () => (payload && typeof payload.html === 'string' ? payload.html : JSON.stringify(payload || {})),
    blob: async () => (payload ? base64ToBlob(payload) : new Blob([]))
  }
}

/** `fetch(url, init)` against this plugin's own routes. */
async function studioFetch(url, init = {}) {
  let body = init && init.body

  if (typeof body === 'string') {
    try {
      body = JSON.parse(body)
    } catch {
      body = undefined
    }
  }

  try {
    return jsonResponse(await rest(String(url), { method: (init && init.method) || 'GET', body }))
  } catch (error) {
    return failedResponse(String(error && error.message ? error.message : error))
  }
}

// --- images ---------------------------------------------------------------------------------

/* The page cannot point an <img> at a relative /api URL: in a remote session that path resolves
 * against the renderer's own origin, where nothing answers. Instead each sheet and thumbnail is
 * fetched through `rest` as base64 and cached as a data URL for the life of the page. */
const ASSET_CACHE = new Map()
const ASSET_PENDING = new Map()

async function loadAsset(key) {
  if (ASSET_CACHE.has(key)) return ASSET_CACHE.get(key)
  if (ASSET_PENDING.has(key)) return ASSET_PENDING.get(key)

  const split = key.indexOf(':')
  const kind = key.slice(0, split)
  const name = key.slice(split + 1)
  const path =
    kind === 'thumb'
      ? `/thumb?name=${encodeURIComponent(name)}`
      : `/specimen?name=${encodeURIComponent(name)}`

  const task = rest(path).then(
    payload => {
      const url = `data:${payload.mime || 'image/jpeg'};base64,${payload.data || ''}`

      ASSET_CACHE.set(key, url)
      ASSET_PENDING.delete(key)

      return url
    },
    error => {
      ASSET_PENDING.delete(key)

      throw error
    }
  )

  ASSET_PENDING.set(key, task)

  return task
}

'''

TAIL = '''
export default {
  id: ID,
  name: 'Studio',

  register(ctx) {
    PLUGIN_CTX = ctx || null

    const t = key => (Object.prototype.hasOwnProperty.call(STUDIO.en, key) ? STUDIO.en[key] : String(key))
    const workspace = STUDIO.workspaceService()

    STUDIO.apply({ ctx, t, workspace })
  }
}
'''

TAIL_APPLY = '''    /**
 * Register the page, its sidebar entry, its palette command and its status chip.
 *
 * The DSH original mounted a sidebar panellist plus a `main` slot; here the page
 * is one route, so the four views' own segmented header stays the only
 * navigation inside it.
 */
function apply({ ctx, t, workspace }) {
  injectStyles()

  ctx.register({
    id: 'page',
    area: ROUTES_AREA,
    data: { path: ROUTE },
    render: () => h(StudioPage, { t, workspace })
  })

  ctx.register({
    id: 'nav',
    area: SIDEBAR_NAV_AREA,
    order: 86,
    data: { path: ROUTE, label: 'Studio', codicon: 'symbol-color' }
  })

  ctx.register({
    id: 'open',
    area: PALETTE_AREA,
    data: {
      id: 'everyday-studio.open',
      label: 'Open Studio',
      keywords: ['design', 'poster', 'deck', 'brand', 'works', 'studio'],
      run: () => host.navigate(ROUTE)
    }
  })

  ctx.register({ id: 'chip', area: STATUSBAR_AREAS.right, order: 122, render: () => h(StudioChip, {}) })
}
'''


def indent_tail() -> str:
    out = []
    for line in TAIL_APPLY.splitlines():
        out.append(("    " + line) if line.strip() else line)
    return "\n".join(out)


def main() -> int:
    text = SRC.read_text(encoding="utf-8")

    start_marker = "  factory(require) {\n"
    end_marker = "\n  },\n});\n"
    start = text.index(start_marker) + len(start_marker)
    end = text.rindex(end_marker)
    body = text[start:end]

    def swap(old: str, new: str, count: int = 1) -> None:
        nonlocal body
        found = body.count(old)
        if found != count:
            raise SystemExit(f"expected {count} of {old[:70]!r}, found {found}")
        body = body.replace(old, new)

    # 1. the wrapper's inner prelude
    swap(
        """    const React = require('react');
    const h = React.createElement;
    const { useCallback, useEffect, useRef, useState } = React;

    const PANEL_ID = 'studio';
    const NS = 'dsh-everyday-studio';
    const STYLE_ATTR = 'data-dsh-everyday-studio-styles';
""",
        """    const h = React.createElement;
    const { useCallback, useEffect, useRef, useState } = React;

    const NS = 'everyday-studio';
    const STYLE_ATTR = 'data-everyday-studio-styles';
""",
    )

    # 2. the page's own token bridge: DSH aliases over Hermes' theme tokens
    swap(
        """    const CSS = `
.stu-page {
  height: 100%; overflow: auto; display: flex; flex-direction: column;""",
        """    const CSS = `
.stu-page {
  /* The DSH alias layer, mapped onto this app's theme tokens once, so every rule below (and
     every fallback it carries) follows the Hermes palette in light and dark alike. */
  /* Raised surfaces (cards, the dialog, specimen sheets) take the app's editor/card
     fill, NOT --ui-bg-primary: that token is a translucent wash meant to sit over the
     window, so text drawn on it lands at ~1.1:1. Form wells take --ui-bg-input, which
     is a solid. */
  --dsw-alias-bg-base: var(--ui-bg-editor, #fff);
  --dsw-alias-bg-input: var(--ui-bg-input, #fcfcfc);
  --dsw-alias-bg-layer-1: var(--ui-bg-secondary, rgba(127,127,127,.04));
  --dsw-alias-bg-layer-2: var(--ui-bg-tertiary, rgba(127,127,127,.10));
  --dsw-alias-bg-mask-1: rgba(0, 0, 0, .45);
  --dsw-alias-bg-mask-drop: rgba(0, 0, 0, .28);
  --dsw-alias-border-l1: var(--dt-border, var(--ui-stroke-secondary, rgba(127,127,127,.24)));
  --dsw-alias-border-l2: var(--ui-stroke-tertiary, rgba(127,127,127,.42));
  --dsw-alias-border-l3: var(--ui-stroke-quaternary, rgba(127,127,127,.5));
  --dsw-alias-brand-primary: var(--theme-primary, var(--ui-accent, #3b6ef6));
  --dsw-alias-card-fill: var(--ui-bg-editor, rgba(127,127,127,.04));
  --dsw-alias-card-fill-hover: var(--ui-control-hover-background, rgba(127,127,127,.08));
  --dsw-alias-interactive-bg-hover: var(--ui-control-hover-background, rgba(127,127,127,.08));
  --dsw-alias-label-primary: var(--ui-text-primary, #111827);
  --dsw-alias-label-primary-foreground: var(--dt-primary-foreground, #fcfcfc);
  --dsw-alias-label-quaternary: var(--ui-text-quaternary, #9ca3af);
  --dsw-alias-label-secondary: var(--ui-text-secondary, #6b7280);
  --dsw-alias-label-tertiary: var(--ui-text-tertiary, #9ca3af);
  --dsw-alias-link: var(--theme-primary, var(--ui-accent, #3b6ef6));
  --dsw-alias-state-error-primary: var(--ui-red, #c62828);
  --dsw-alias-state-success-primary: var(--ui-green, #2e7d32);
  --dsw-alias-toast-bg: var(--ui-bg-elevated, #353636);
  --dsw-alias-toast-label: var(--ui-text-primary, #fff);

  height: 100%; overflow: auto; display: flex; flex-direction: column;""",
    )

    swap("      tag.dataset.plugin = 'dsh-everyday-studio';", "      tag.dataset.plugin = ID;")

    # 3. the list read
    swap(
        """    async function call(relative) {
      const response = await fetch(new URL(relative, document.baseURI).toString(), {
        credentials: 'same-origin',
        cache: 'no-store',
      });
      const text = await response.text();
      let payload = null;
      try {
        payload = text ? JSON.parse(text) : null;
      } catch {
        /* non-JSON body */
      }
      if (!response.ok || payload?.ok === false) {
        throw new Error(payload?.error ?? `HTTP ${response.status}`);
      }
      return payload;
    }""",
        """    async function call(path) {
      return rest(path);
    }""",
    )

    swap("        const read = () => call('api/studio');", "        const read = () => call('/works');")

    # 4. the brand route
    swap(
        """    function brandUrl() {
      const base = typeof document !== 'undefined' && document.baseURI ? document.baseURI : 'http://localhost/';
      return new URL('api/studio/brand', base).toString();
    }""",
        """    function brandUrl() {
      return '/brand';
    }""",
    )

    # 5. the asset + document URL builders become route paths
    swap(
        """    function thumbUrl(work) {
      const name = typeof work?.thumb === 'string' ? work.thumb : '';
      if (!name) return null;
      const base = typeof document !== 'undefined' && document.baseURI ? document.baseURI : 'http://localhost/';
      return new URL(`api/studio/thumb?name=${encodeURIComponent(name)}`, base).toString();
    }""",
        """    function thumbUrl(work) {
      const name = typeof work?.thumb === 'string' ? work.thumb : '';
      return name ? `thumb:${name}` : null;
    }""",
    )

    swap(
        """    function specimenUrl(name) {
      const file = typeof name === 'string' ? name.trim() : '';
      if (!file) return null;
      const base = typeof document !== 'undefined' && document.baseURI ? document.baseURI : 'http://localhost/';
      return new URL(`api/studio/specimen?name=${encodeURIComponent(file)}`, base).toString();
    }""",
        """    function specimenUrl(name) {
      const file = typeof name === 'string' ? name.trim() : '';
      return file ? `specimen:${file}` : null;
    }

    /** One cached image as a data URL. A key is `thumb:<file>` or `specimen:<file>`. */
    function useAsset(key) {
      const [url, setUrl] = useState(() => (key ? ASSET_CACHE.get(key) || null : null));
      useEffect(() => {
        if (!key) {
          setUrl(null);
          return undefined;
        }
        const cached = ASSET_CACHE.get(key);
        if (cached) {
          setUrl(cached);
          return undefined;
        }
        let alive = true;
        setUrl(null);
        loadAsset(key).then(
          (value) => {
            if (alive) setUrl(value);
          },
          () => {
            /* a missing sheet keeps the placeholder */
          },
        );
        return () => {
          alive = false;
        };
      }, [key]);
      return key ? url : null;
    }""",
    )

    swap(
        """    function previewUrl(work) {
      const id = typeof work?.id === 'string' ? work.id : '';
      const base = typeof document !== 'undefined' && document.baseURI ? document.baseURI : 'http://localhost/';
      return new URL(`api/studio/preview?id=${encodeURIComponent(id)}`, base).toString();
    }""",
        """    function previewUrl(work) {
      const id = typeof work?.id === 'string' ? work.id : '';
      return `/preview?id=${encodeURIComponent(id)}`;
    }""",
    )

    swap(
        """    function exportUrl(work, format) {
      const id = typeof work?.id === 'string' ? work.id : '';
      const kind = format === 'pdf' ? 'pdf' : 'png';
      const base = typeof document !== 'undefined' && document.baseURI ? document.baseURI : 'http://localhost/';
      return new URL(`api/studio/export?id=${encodeURIComponent(id)}&format=${kind}`, base).toString();
    }""",
        """    function exportUrl(work, format) {
      const id = typeof work?.id === 'string' ? work.id : '';
      const kind = format === 'pdf' ? 'pdf' : 'png';
      return `/export?id=${encodeURIComponent(id)}&format=${kind}`;
    }""",
    )

    # 6. the two <img> sites read the cache
    swap(
        """    function Thumb({ work }) {
      const src = thumbUrl(work);""",
        """    function Thumb({ work }) {
      const src = useAsset(thumbUrl(work));""",
    )

    swap(
        """    function Specimen({ name, t, loading = 'lazy' }) {
      const [failed, setFailed] = useState(false);
      const src = specimenUrl(name);
      if (!src || failed) {""",
        """    function Specimen({ name, t, loading = 'lazy' }) {
      const [failed, setFailed] = useState(false);
      const src = useAsset(specimenUrl(name));
      if (!src || failed) {""",
    )

    # 7. preview: probe returns the HTML, the frame renders it as srcDoc
    swap(
        """    async function probePreview(fetchImpl, work) {
      try {
        const response = await fetchImpl(previewUrl(work), { credentials: 'same-origin', cache: 'no-store' });
        if (response.ok) return { ok: true };
        let error = null;
        try {
          const payload = await response.json();
          if (payload && typeof payload.error === 'string' && payload.error) error = payload.error;
        } catch {
          // The failed state still reads; the detail is optional.
        }
        return { ok: false, error };
      } catch {
        return { ok: false, error: null };
      }
    }""",
        """    async function probePreview(fetchImpl, work) {
      try {
        const response = await fetchImpl(previewUrl(work), { credentials: 'same-origin', cache: 'no-store' });
        let payload = null;
        try {
          payload = await response.json();
        } catch {
          payload = null;
        }
        if (response.ok && payload && payload.ok !== false && typeof payload.html === 'string') {
          return { ok: true, html: payload.html, title: payload.title || work.title || '' };
        }
        return { ok: false, error: (payload && typeof payload.error === 'string' && payload.error) || null };
      } catch (error) {
        return { ok: false, error: String(error?.message ?? error) };
      }
    }""",
    )

    swap(
        """    function PreviewBody({ work, state, failure, onFailed, t }) {
      if (state === 'failed') {
        return h('p', { className: 'stu-hint', role: 'alert', title: failure ?? undefined }, t('previewFailed'));
      }
      if (state === 'checking') {
        return h('p', { className: 'stu-hint', role: 'status', 'aria-busy': true }, t('previewLoading'));
      }
      return h('iframe', {
        className: 'stu-frame',
        title: t('preview'),
        sandbox: 'allow-scripts',
        src: previewUrl(work),
        onError: onFailed,
      });
    }""",
        """    function PreviewBody({ work, state, failure, html, onFailed, t }) {
      if (state === 'failed') {
        return h('p', { className: 'stu-hint', role: 'alert', title: failure ?? undefined }, t('previewFailed'));
      }
      if (state === 'checking') {
        return h('p', { className: 'stu-hint', role: 'status', 'aria-busy': true }, t('previewLoading'));
      }
      /* The document arrives over `rest` and is rendered as srcDoc: an opaque origin, scripts only,
         with no path a delivered page could use to reach this app's own origin. */
      return h('iframe', {
        className: 'stu-frame',
        title: t('preview'),
        sandbox: 'allow-scripts',
        srcDoc: html ?? '',
        onError: onFailed,
      });
    }""",
    )

    swap(
        """      const [state, setState] = useState('checking');
      const [failure, setFailure] = useState(null);""",
        """      const [state, setState] = useState('checking');
      const [failure, setFailure] = useState(null);
      const [html, setHtml] = useState(null);""",
    )

    swap(
        """        probePreview(fetch, work).then((result) => {
          if (!alive) return;
          if (result.ok) {
            setState('ready');
          } else {""",
        """        probePreview(studioFetch, work).then((result) => {
          if (!alive) return;
          if (result.ok) {
            setHtml(result.html ?? '');
            setState('ready');
          } else {""",
    )

    swap(
        """            h(PreviewBody, { work, state, failure, onFailed: () => setState('failed'), t }),""",
        """            h(PreviewBody, { work, state, failure, html, onFailed: () => setState('failed'), t }),""",
    )

    # 8. drafting: a review sheet instead of a prefilled composer
    start_draft = body.index("    /**\n     * The Workspace service, or null.")
    end_draft = body.index("    /** The file name a download response asked for, or a safe fallback. */")
    body = body[:start_draft] + DRAFTING + body[end_draft:]

    # 9. the export + brand calls go through the shim
    swap("        const result = await downloadExport(fetch, work, format);", "        const result = await downloadExport(studioFetch, work, format);")
    swap("        fetchBrand(fetch).then(", "        fetchBrand(studioFetch).then(")
    swap("        saveBrand(fetch, brandDraft).then(", "        saveBrand(studioFetch, brandDraft).then(")

    # 10. the page keeps the review sheet at its own level
    swap(
        """      const [draftError, setDraftError] = useState(null);""",
        """      const [draftError, setDraftError] = useState(null);
      const pendingPrompt = usePendingPrompt();""",
    )

    swap(
        """          current ? h(PreviewOverlay, { work: current, onClose: closePreview, t }) : null,
        ].filter(Boolean),""",
        """          current ? h(PreviewOverlay, { work: current, onClose: closePreview, t }) : null,
          pendingPrompt
            ? h(DraftReview, {
                text: pendingPrompt,
                onClose: () => setPendingPrompt(null),
                t,
              })
            : null,
        ].filter(Boolean),""",
    )

    # 11. the status chip
    swap(
        """    /* ── the page ─────────────────────────────────────────────────────────── */

    function StudioPage({ t, workspace }) {""",
        """    /* ── the status chip ──────────────────────────────────────────────────── */

    /** A one-line count in the statusbar, so the page is noticed before it is opened. */
    function StudioChip() {
      const [count, setCount] = useState(null);
      useEffect(() => {
        let alive = true;
        rest('/works').then(
          (payload) => {
            if (!alive) return;
            setCount(Array.isArray(payload.works) ? payload.works.length : 0);
          },
          () => {
            /* a chip that cannot read stays blank */
          },
        );
        return () => {
          alive = false;
        };
      }, []);
      return h(
        'button',
        {
          type: 'button',
          title: 'Open the Studio',
          onClick: () => host.navigate(ROUTE),
          style: {
            display: 'inline-flex',
            alignItems: 'center',
            gap: 5,
            height: 22,
            padding: '0 7px',
            border: '1px solid var(--ui-border, rgba(127,127,127,.32))',
            borderRadius: 6,
            background: 'transparent',
            color: 'var(--ui-text-secondary, #6b7280)',
            font: 'inherit',
            fontSize: 11,
            cursor: 'pointer',
            whiteSpace: 'nowrap',
          },
        },
        'Studio',
        count === null ? null : h('span', { style: { color: 'var(--ui-text-tertiary, #9ca3af)' } }, String(count)),
      );
    }

    /* ── the page ─────────────────────────────────────────────────────────── */

    function StudioPage({ t, workspace }) {""",
    )

    # 11b. the review sheet's copy, and the one line the prompts carry
    swap(
        """      draft: 'Draft it',
      draftNote: 'Opens a new conversation with the words written out — review, then send.',""",
        """      draft: 'Draft it',
      draftNote: 'Opens the brief for review — read it, then start the conversation.',
      reviewTitle: 'Start this brief',
      reviewBody: 'This is what the studio will be asked. Edit it if you want, then start.',
      start: 'Start in chat',
      starting: 'Starting…',
      cancel: 'Never mind',""",
    )
    swap(
        """.stu-dialogbody > .stu-hint { margin: 0; padding: 4px 2px; }""",
        """.stu-dialogbody > .stu-hint { margin: 0; padding: 4px 2px; }
/* The review sheet is a form, not a framed document: it takes the height its brief needs. */
.stu-review { height: auto; max-height: min(92vh, 900px); }
.stu-review .stu-dialogbody { flex: 0 1 auto; }
.stu-review .stu-actions { padding-top: 2px; }""",
    )

    swap(
        """.stu-input, .stu-select, .stu-area {
  height: 28px; padding: 0 8px; box-sizing: border-box;
  border: 1px solid var(--dsw-alias-border-l1, rgba(127,127,127,.24)); border-radius: 7px;
  background: var(--dsw-alias-bg-base, #fff); color: var(--dsw-alias-label-primary, #111827);""",
        """.stu-input, .stu-select, .stu-area {
  height: 28px; padding: 0 8px; box-sizing: border-box;
  border: 1px solid var(--dsw-alias-border-l1, rgba(127,127,127,.24)); border-radius: 7px;
  /* A solid well, and a native control told which scheme to paint its own dropdown in. */
  background: var(--dsw-alias-bg-input, var(--dsw-alias-bg-base, #fff));
  color: var(--dsw-alias-label-primary, #111827);
  color-scheme: light dark;
  -webkit-appearance: none; appearance: none;""",
    )

    swap(
        """.stu-swatch input[type="color"] {
  width: 36px; height: 28px; padding: 0; cursor: pointer;
  border: 1px solid var(--dsw-alias-border-l1, rgba(127,127,127,.24)); border-radius: 6px;
  background: var(--dsw-alias-bg-base, #fff);
}""",
        """.stu-swatch input[type="color"] {
  width: 36px; height: 28px; padding: 0; cursor: pointer;
  border: 1px solid var(--dsw-alias-border-l1, rgba(127,127,127,.24)); border-radius: 6px;
  background: var(--dsw-alias-bg-input, var(--dsw-alias-bg-base, #fff));
}""",
    )

    swap(
        """.stu-kindselect option {
  font-size: 16px; font-weight: 500;
  color: var(--dsw-alias-label-primary, #111827);
  background: var(--dsw-alias-bg-base, #fff);
}""",
        """.stu-kindselect option {
  font-size: 16px; font-weight: 500;
  /* The popup is painted by the UA from these two, so give it a solid pair. */
  color: var(--dsw-alias-label-primary, #111827);
  background: var(--dsw-alias-bg-input, var(--dsw-alias-bg-base, #fff));
}""",
    )

    swap(
        "    const EDIT_HINT = 'This is a starting point — edit it before sending.';",
        "    const EDIT_HINT = 'This is a starting point — read it, edit it if you want, then start.';",
    )

    # 12. registration
    start_apply = body.index("    /** Register the panel entry, the page it selects, and the resources they need. */")
    end_apply = body.index("      apply,\n")
    start_return = body.rindex("    return {\n", 0, end_apply)
    body = body[:start_apply] + indent_tail() + "\n" + body[start_return:]
    body = body.replace("      inject: ['slots', 'locale', 'uiWorkspace'],\n", "")

    body = body.replace("    return {\n      apply,\n", "    return {\n      apply,\n      en,\n      workspaceService,\n", 1)

    # the build stamp, rendered small at the foot of the page
    body = body.replace(
        """          body,
          current ?""",
        """          body,
          h(
            'p',
            { className: 'stu-hint', style: { marginTop: 'auto', opacity: .35, fontSize: 10, paddingTop: 10 } },
            BUILD,
          ),
          current ?""",
    )

    out = HEAD + "const STUDIO = (() => {\n" + body + "\n})();\n" + DRAFTING_EXTRA + TAIL
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(out, encoding="utf-8")
    print(f"wrote {OUT} ({len(out.splitlines())} lines)")
    return 0


DRAFTING = """    /*
     * Starting a turn.
     *
     * DSH's page parks a brief in a composer and sends nothing. Hermes has no
     * prefill door — a page can only submit — so the page keeps that promise the
     * only way it can: the drafted brief opens a review sheet with the words in
     * an editable box, and nothing reaches the model until Start in chat is
     * pressed.
     */

    const REVIEW = { pending: null, listeners: new Set() };

    function setPendingPrompt(next) {
      REVIEW.pending = next;
      REVIEW.listeners.forEach((listener) => listener(next));
    }

    /** The brief waiting for review, shared by the page and the panels that ask for it. */
    function usePendingPrompt() {
      const [pending, setPending] = useState(REVIEW.pending);
      useEffect(() => {
        REVIEW.listeners.add(setPending);
        setPending(REVIEW.pending);
        return () => REVIEW.listeners.delete(setPending);
      }, []);
      return pending;
    }

    /** Whether this surface can start a turn at all. */
    function turnAvailable() {
      return Boolean(host && typeof host.request === 'function');
    }

    /** Mint a conversation, submit the brief and put the person in front of it. */
    async function startTurn(text) {
      const prompt = typeof text === 'string' ? text.trim() : '';
      if (!prompt) return { ok: false, error: 'The brief is empty.' };
      if (!turnAvailable()) return { ok: false, error: 'This window cannot start a conversation.' };

      const profileAtom = host.state && host.state.profile;
      const profile = profileAtom && typeof profileAtom.get === 'function' ? profileAtom.get() : undefined;
      const title = prompt.slice(0, 60);
      let created = null;

      for (const params of [
        { profile, title, source: 'desktop' },
        { title, source: 'desktop' },
      ]) {
        try {
          created = await host.request('session.create', params);
          if (created && created.session_id) break;
        } catch {
          created = null;
        }
      }

      const sessionId = created && created.session_id;
      if (!sessionId) return { ok: false, error: 'Could not open a new conversation. Your brief is still here.' };

      const stored = created.stored_session_id || created.session_id;

      try {
        await host.request('prompt.submit', { profile, session_id: sessionId, text: prompt });
      } catch (error) {
        return {
          ok: false,
          error: `The conversation opened, but the brief did not send: ${String(error?.message ?? error)}`,
        };
      }

      try {
        if (typeof host.openSession === 'function') host.openSession(stored, { profile, intent: 'in-place' });
        else host.navigate(`/session/${encodeURIComponent(stored)}`);
      } catch {
        /* the conversation exists; the page just cannot follow it */
      }

      return { ok: true };
    }

    /**
     * The page's stand-in for DSH's Workspace service: the same `startSession`
     * shape the draft helpers call, backed by a review sheet rather than a
     * composer this app does not expose.
     */
    function workspaceService() {
      if (!turnAvailable()) return null;
      return {
        startSession: (_target, options) => {
          setPendingPrompt(String(options?.prompt ?? ''));
          return true;
        },
      };
    }

    /**
     * Put `prompt` in front of the person for review.
     * @returns {boolean} whether a review sheet was opened.
     */
    function startSessionFor(service, prompt) {
      const text = typeof prompt === 'string' ? prompt.trim() : '';
      if (!text) return false;
      if (!service || typeof service.startSession !== 'function') return false;
      service.startSession(undefined, { prompt: text });
      return true;
    }

    /**
     * Draft a free brief.
     * @param {object|null} service - the turn service.
     * @param {string} brief - what the user typed.
     * @param {string} [brandName] - the saved kit's name, when one exists.
     * @returns {boolean} whether a review sheet was opened.
     */
    function draftBrief(service, brief, brandName) {
      const text = typeof brief === 'string' ? brief.trim() : '';
      if (!text) return false;
      return startSessionFor(service, freeBrief(text, brandName));
    }

    /**
     * Ask for a conversation and describe the outcome for the page.
     * @returns {{ok: boolean, error?: string, detail?: string}} the outcome.
     */
    function draftFrom(service, prompt, t) {
      if (!service) return { ok: false, error: t('draftUnavailable') };
      try {
        return startSessionFor(service, prompt) ? { ok: true } : { ok: false, error: t('draftUnavailable') };
      } catch (cause) {
        return { ok: false, error: t('draftFailed'), detail: String(cause?.message ?? cause) };
      }
    }

    /**
     * The review sheet: the drafted brief in an editable box, and the one action
     * that starts the turn. Escape closes it, like the preview dialog.
     */
    function DraftReview({ text, onClose, t }) {
      const [value, setValue] = useState(text);
      const [busy, setBusy] = useState(false);
      const [error, setError] = useState(null);
      const dialog = useRef(null);
      const box = useRef(null);

      /* Focus the brief itself: the caret belongs where the words are, and the dialog container
         keeps tabIndex -1 only so the tab ring has somewhere to start and end. */
      useEffect(() => {
        const node = box.current;
        if (node && typeof node.focus === 'function') node.focus();
        const onKey = (event) => {
          if (event.key === 'Escape' && !busy) {
            event.preventDefault();
            onClose();
          }
        };
        document.addEventListener('keydown', onKey);
        return () => document.removeEventListener('keydown', onKey);
      }, [onClose, busy]);

      const start = useCallback(() => {
        if (busy || !value.trim()) return;
        setBusy(true);
        setError(null);
        startTurn(value).then(
          (outcome) => {
            setBusy(false);
            if (!outcome.ok) {
              setError(outcome.error || t('draftFailed'));
              return;
            }
            onClose();
          },
          (cause) => {
            setBusy(false);
            setError(String(cause?.message ?? cause));
          },
        );
      }, [busy, value, onClose, t]);

      return h(
        'div',
        { className: 'stu-overlay', role: 'presentation' },
        h(
          'div',
          {
            className: 'stu-dialog stu-review',
            role: 'dialog',
            'aria-modal': 'true',
            'aria-label': t('reviewTitle'),
            tabIndex: -1,
            ref: dialog,
          },
          h(
            'div',
            { className: 'stu-dialoghead' },
            h('h2', null, t('reviewTitle')),
            h('button', { type: 'button', className: 'stu-btn', onClick: onClose }, t('close')),
          ),
          h(
            'div',
            { className: 'stu-dialogbody' },
            h('p', { className: 'stu-hint' }, t('reviewBody')),
            h('textarea', {
              ref: box,
              value,
              rows: 14,
              spellCheck: false,
              onChange: (event) => setValue(event.target.value),
              style: {
                width: '100%',
                minHeight: 240,
                resize: 'vertical',
                padding: '12px 14px',
                borderRadius: 10,
                border: '1px solid var(--dsw-alias-border-l1, rgba(127,127,127,.24))',
                background: 'var(--dsw-alias-bg-base, #fff)',
                color: 'var(--dsw-alias-label-primary, #111827)',
                fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
                fontSize: 12.5,
                lineHeight: 1.55,
              },
            }),
            error ? h('p', { className: 'stu-hint', role: 'alert' }, error) : null,
            h(
              'div',
              { className: 'stu-actions' },
              h(
                'button',
                {
                  type: 'button',
                  className: 'stu-btn stu-primary',
                  disabled: busy || !value.trim(),
                  onClick: start,
                },
                busy ? t('starting') : t('start'),
              ),
              h('button', { type: 'button', className: 'stu-btn', onClick: onClose }, t('cancel')),
            ),
          ),
        ),
      );
    }
"""

DRAFTING_EXTRA = """
STUDIO.applyBuild = BUILD;
STUDIO.ID = ID;
STUDIO.ROUTE = ROUTE;

export { BUILD, ID, ROUTE };
"""

if __name__ == "__main__":
    sys.exit(main())
