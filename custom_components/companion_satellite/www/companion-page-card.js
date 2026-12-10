/*
 * companion-page-card — affiche une page Companion entière comme un Stream Deck.
 * Servie et chargée automatiquement par l'intégration companion_satellite.
 *
 * type: custom:companion-page-card
 * page: 56            # obligatoire
 * host: 10.0.0.5      # facultatif, si plusieurs serveurs Companion
 * columns: 8          # facultatif, déduit des touches sinon
 * rows: 4             # facultatif, idem
 * gap: 8              # espace entre touches (px)
 * radius: 12          # arrondi des touches (px)
 * title: Régie        # facultatif
 */
const VERSION = "0.2.0";

class CompanionPageCard extends HTMLElement {
  setConfig(config) {
    if (config.page === undefined || config.page === null || config.page === "") {
      throw new Error("companion-page-card : « page » est obligatoire");
    }
    this._config = {
      gap: 8,
      radius: 12,
      ...config,
      page: Number(config.page),
    };
    this._layoutKey = null;
    this._cells = new Map();
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this._renderShell();
    if (this._hass) this.hass = this._hass;
  }

  _renderShell() {
    const c = this._config;
    this.shadowRoot.innerHTML = `
      <style>
        ha-card {
          background: #000;
          padding: ${c.gap}px;
          border-radius: calc(var(--ha-card-border-radius, 12px));
          overflow: hidden;
        }
        .title {
          color: #ddd;
          font: 600 14px/1.2 var(--ha-font-family-body, sans-serif);
          margin: 0 2px ${c.gap}px;
          letter-spacing: .04em;
          text-transform: uppercase;
        }
        .grid { display: grid; gap: ${c.gap}px; }
        .key {
          position: relative;
          aspect-ratio: 1 / 1;
          border-radius: ${c.radius}px;
          background: #111;
          box-shadow: inset 0 0 0 2px #1c1c1c, 0 2px 4px rgba(0,0,0,.7);
          overflow: hidden;
          cursor: pointer;
          user-select: none;
          -webkit-tap-highlight-color: transparent;
          transition: transform 60ms ease, filter 60ms ease;
          touch-action: manipulation;
        }
        .key img {
          width: 100%; height: 100%;
          display: block; object-fit: cover;
          pointer-events: none;
        }
        .key.down { transform: scale(0.94); filter: brightness(1.25); }
        .key.unavailable { opacity: .35; cursor: default; }
        .key.empty { cursor: default; box-shadow: inset 0 0 0 2px #141414; background: #070707; }
        .msg { color: #aaa; padding: 12px; font: 13px var(--ha-font-family-body, sans-serif); }
      </style>
      <ha-card>
        ${c.title ? `<div class="title"></div>` : ""}
        <div class="grid"></div>
      </ha-card>`;
    if (c.title) this.shadowRoot.querySelector(".title").textContent = c.title;
    this._grid = this.shadowRoot.querySelector(".grid");
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._config || !this._grid) return;
    const { page, host } = this._config;

    const keys = new Map();
    let maxRow = -1;
    let maxCol = -1;
    for (const st of Object.values(hass.states)) {
      if (!st.entity_id.startsWith("image.")) continue;
      const a = st.attributes;
      if (a.page !== page || a.location === undefined || a.companion_host === undefined) continue;
      if (host && a.companion_host !== host) continue;
      keys.set(`${a.row}/${a.column}`, st);
      maxRow = Math.max(maxRow, a.row);
      maxCol = Math.max(maxCol, a.column);
    }

    const rows = Number(this._config.rows) || maxRow + 1;
    const cols = Number(this._config.columns) || maxCol + 1;

    if (rows <= 0 || cols <= 0) {
      if (this._layoutKey !== "none") {
        this._grid.innerHTML = `<div class="msg">Aucune touche suivie pour la page ${page}.
          Ajoute « ${page} » dans les options de l'intégration Companion Satellite.</div>`;
        this._layoutKey = "none";
        this._cells.clear();
      }
      return;
    }

    const layoutKey = `${rows}x${cols}`;
    if (layoutKey !== this._layoutKey) this._buildGrid(rows, cols);

    for (const [pos, cell] of this._cells) {
      const st = keys.get(pos);
      this._updateCell(cell, st);
    }
  }

  _buildGrid(rows, cols) {
    this._layoutKey = `${rows}x${cols}`;
    this._grid.innerHTML = "";
    this._grid.style.gridTemplateColumns = `repeat(${cols}, minmax(0, 1fr))`;
    this._cells.clear();
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const el = document.createElement("div");
        el.className = "key empty";
        const img = document.createElement("img");
        img.alt = "";
        img.draggable = false;
        el.appendChild(img);
        const cell = { el, img, src: null, location: null, available: false };
        this._bindPress(cell);
        this._grid.appendChild(el);
        this._cells.set(`${r}/${c}`, cell);
      }
    }
  }

  _updateCell(cell, st) {
    if (!st) {
      cell.location = null;
      cell.el.className = "key empty";
      if (cell.src !== null) {
        cell.img.removeAttribute("src");
        cell.src = null;
      }
      return;
    }
    cell.location = st.attributes.location;
    cell.host = st.attributes.companion_host;
    cell.available = st.state !== "unavailable";
    cell.el.classList.remove("empty");
    cell.el.classList.toggle("unavailable", !cell.available);
    cell.el.title = st.attributes.text || st.attributes.friendly_name || cell.location;

    const pic = st.attributes.entity_picture;
    if (pic && st.state !== "unknown" && st.state !== "unavailable") {
      const src = `${pic}${pic.includes("?") ? "&" : "?"}v=${encodeURIComponent(st.state)}`;
      if (src !== cell.src) {
        // Précharge pour éviter un clignotement entre deux rendus
        const next = new Image();
        next.onload = () => {
          if (cell.src === src) cell.img.src = src;
        };
        next.src = src;
        cell.src = src;
      }
    }
  }

  _bindPress(cell) {
    const el = cell.el;
    const release = () => el.classList.remove("down");
    el.addEventListener("pointerdown", () => {
      if (cell.location && cell.available) el.classList.add("down");
    });
    el.addEventListener("pointerup", release);
    el.addEventListener("pointerleave", release);
    el.addEventListener("pointercancel", release);
    el.addEventListener("click", () => {
      if (!cell.location || !cell.available || !this._hass) return;
      const data = { location: cell.location };
      if (this._config.host || cell.host) data.host = this._config.host || cell.host;
      this._hass.callService("companion_satellite", "press", data).catch((err) => {
        console.error("companion-page-card", err);
      });
      if (navigator.vibrate) navigator.vibrate(10);
    });
  }

  getCardSize() {
    const rows = this._layoutKey && this._layoutKey !== "none" ? Number(this._layoutKey.split("x")[0]) : 4;
    return rows * 2 + (this._config && this._config.title ? 1 : 0);
  }

  getGridOptions() {
    return { columns: "full", min_columns: 6 };
  }

  static getStubConfig(hass) {
    const st = Object.values(hass.states).find(
      (s) => s.entity_id.startsWith("image.") && s.attributes.companion_host !== undefined
    );
    return { page: st ? st.attributes.page : 1 };
  }
}

if (!customElements.get("companion-page-card")) {
  customElements.define("companion-page-card", CompanionPageCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "companion-page-card",
    name: "Companion – page Stream Deck",
    description: "Affiche une page Bitfocus Companion entière, touches pressables.",
    preview: false,
  });
  console.info(`%c COMPANION-PAGE-CARD %c ${VERSION} `, "background:#000;color:#fff", "background:#c0392b;color:#fff");
}
