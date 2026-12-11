/*
 * companion-page-card — affiche une surface Satellite Companion comme un Stream Deck.
 * Servie et chargée automatiquement par l'intégration companion_satellite.
 *
 * type: custom:companion-page-card
 * surface: Salon      # facultatif : nom ou DEVICEID de la surface (sinon la première)
 * gap: 8              # espace entre touches (px)
 * radius: 12          # arrondi des touches (px)
 * border_color: "#bbb"  # couleur du contour des touches ("none" pour l'enlever)
 * border_width: 2      # épaisseur du contour (px)
 * title: Régie        # facultatif
 *
 * Appui = touche enfoncée tant que le doigt reste dessus (les actions « hold »
 * de Companion fonctionnent), comme sur un vrai Stream Deck.
 */
const VERSION = "0.3.1";

class CompanionPageCard extends HTMLElement {
  setConfig(config) {
    this._config = { gap: 8, radius: 12, border_color: "#bbb", border_width: 2, ...(config || {}) };
    this._layoutKey = null;
    this._cells = new Map();
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this._renderShell();
    if (this._hass) this.hass = this._hass;
  }

  _renderShell() {
    const c = this._config;
    const border = c.border_color === "none" || Number(c.border_width) === 0
      ? "none"
      : `${Number(c.border_width) || 2}px solid ${c.border_color}`;
    this.shadowRoot.innerHTML = `
      <style>
        ha-card { background: #000; padding: ${c.gap}px; overflow: hidden; }
        .title {
          color: #ddd; font: 600 14px/1.2 var(--ha-font-family-body, sans-serif);
          margin: 0 2px ${c.gap}px; letter-spacing: .04em; text-transform: uppercase;
        }
        .grid { display: grid; gap: ${c.gap}px; }
        .key {
          position: relative; aspect-ratio: 1 / 1; border-radius: ${c.radius}px;
          box-sizing: border-box; border: ${border};
          background: #0a0a0a; overflow: hidden; cursor: pointer; user-select: none;
          box-shadow: 0 2px 4px rgba(0,0,0,.7);
          -webkit-tap-highlight-color: transparent; touch-action: none;
          transition: transform 60ms ease, filter 60ms ease;
        }
        .key img { width: 100%; height: 100%; display: block; object-fit: cover; pointer-events: none; }
        .key.down { transform: scale(0.94); filter: brightness(1.25); }
        .grid.offline .key { opacity: .35; cursor: default; }
        .msg { color: #aaa; padding: 12px; font: 13px var(--ha-font-family-body, sans-serif); }
      </style>
      <ha-card>
        ${c.title ? `<div class="title"></div>` : ""}
        <div class="grid"></div>
      </ha-card>`;
    if (c.title) this.shadowRoot.querySelector(".title").textContent = c.title;
    this._grid = this.shadowRoot.querySelector(".grid");
  }

  _findKeys(hass) {
    const wanted = this._config.surface;
    let surface = null;
    const keys = new Map();
    let meta = null;
    for (const st of Object.values(hass.states)) {
      if (!st.entity_id.startsWith("image.")) continue;
      const a = st.attributes;
      if (a.companion_surface === undefined) continue;
      if (wanted && wanted !== a.companion_surface && wanted !== a.surface_name) continue;
      if (surface === null) surface = a.companion_surface;
      if (a.companion_surface !== surface) continue;
      keys.set(`${a.row}/${a.column}`, st);
      meta = a;
    }
    return { surface, keys, meta };
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._config || !this._grid) return;
    const { surface, keys, meta } = this._findKeys(hass);

    if (!surface) {
      if (this._layoutKey !== "none") {
        this._grid.innerHTML = `<div class="msg">Aucune surface Companion Satellite trouvée${
          this._config.surface ? ` pour « ${this._config.surface} »` : ""
        }.</div>`;
        this._layoutKey = "none";
        this._cells.clear();
      }
      return;
    }

    this._surface = surface;
    const rows = meta.surface_rows;
    const cols = meta.surface_columns;
    const layoutKey = `${surface}:${rows}x${cols}`;
    if (layoutKey !== this._layoutKey) this._buildGrid(layoutKey, rows, cols);

    let online = false;
    for (const [pos, cell] of this._cells) {
      const st = keys.get(pos);
      if (st && st.state !== "unavailable") online = true;
      this._updateCell(cell, st);
    }
    this._online = online;
    this._grid.classList.toggle("offline", !online);
  }

  _buildGrid(layoutKey, rows, cols) {
    this._layoutKey = layoutKey;
    this._grid.innerHTML = "";
    this._grid.style.gridTemplateColumns = `repeat(${cols}, minmax(0, 1fr))`;
    this._cells.clear();
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const el = document.createElement("div");
        el.className = "key";
        const img = document.createElement("img");
        img.alt = "";
        img.draggable = false;
        el.appendChild(img);
        const cell = { el, img, src: null, row: r, column: c, down: false };
        this._bindPress(cell);
        this._grid.appendChild(el);
        this._cells.set(`${r}/${c}`, cell);
      }
    }
  }

  _updateCell(cell, st) {
    if (!st) return;
    cell.el.title = st.attributes.text || "";
    const pic = st.attributes.entity_picture;
    if (!pic || st.state === "unknown" || st.state === "unavailable") return;
    const src = `${pic}${pic.includes("?") ? "&" : "?"}v=${encodeURIComponent(st.state)}`;
    if (src === cell.src) return;
    cell.src = src;
    const next = new Image(); // préchargement : pas de clignotement entre deux rendus
    next.onload = () => {
      if (cell.src === src) cell.img.src = src;
    };
    next.src = src;
  }

  _send(cell, pressed) {
    if (!this._hass) return;
    this._hass
      .callService("companion_satellite", "press", {
        surface: this._surface,
        row: cell.row,
        column: cell.column,
        pressed,
      })
      .catch((err) => console.error("companion-page-card", err));
  }

  _bindPress(cell) {
    const el = cell.el;
    const release = (ev) => {
      if (!cell.down) return;
      cell.down = false;
      el.classList.remove("down");
      if (ev && ev.pointerId !== undefined && el.hasPointerCapture && el.hasPointerCapture(ev.pointerId)) {
        el.releasePointerCapture(ev.pointerId);
      }
      this._send(cell, false);
    };
    el.addEventListener("pointerdown", (ev) => {
      if (!this._online || cell.down) return;
      if (ev.button !== undefined && ev.button > 0) return;
      cell.down = true;
      el.classList.add("down");
      if (el.setPointerCapture && ev.pointerId !== undefined) {
        try { el.setPointerCapture(ev.pointerId); } catch (_) { /* ignore */ }
      }
      this._send(cell, true);
      if (navigator.vibrate) navigator.vibrate(10);
    });
    el.addEventListener("pointerup", release);
    el.addEventListener("pointercancel", release);
    el.addEventListener("lostpointercapture", release);
    el.addEventListener("contextmenu", (ev) => ev.preventDefault());
  }

  disconnectedCallback() {
    for (const cell of this._cells.values()) {
      if (cell.down) {
        cell.down = false;
        this._send(cell, false);
      }
    }
  }

  getCardSize() {
    const m = /(\d+)x\d+$/.exec(this._layoutKey || "");
    const rows = m ? Number(m[1]) : 4;
    return rows * 2 + (this._config && this._config.title ? 1 : 0);
  }

  getGridOptions() {
    return { columns: "full", min_columns: 6 };
  }

  static getStubConfig() {
    return {};
  }
}

if (!customElements.get("companion-page-card")) {
  customElements.define("companion-page-card", CompanionPageCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "companion-page-card",
    name: "Companion – Stream Deck",
    description: "Affiche une surface Satellite Companion, touches pressables.",
    preview: false,
  });
  console.info(`%c COMPANION-PAGE-CARD %c ${VERSION} `, "background:#000;color:#fff", "background:#c0392b;color:#fff");
}
