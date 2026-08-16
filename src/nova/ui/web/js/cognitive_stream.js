/**
 * Project NOVA 2.0 - Cognitive Stream Manager
 * Renders real-time thoughts, metacognitive critiques, dreams, and mission events with markdown formatting.
 */

export class CognitiveStreamViewer {
  constructor(feedElementId = "stream-feed", countElementId = "stream-event-count") {
    this.feed = document.getElementById(feedElementId);
    this.countBadge = document.getElementById(countElementId);
    this.autoscroll = true;
    this.activeFilter = "all";
    this.events = [];
    this.totalCount = 0;

    this._bindControls();
  }

  _bindControls() {
    const btnAuto = document.getElementById("btn-stream-autoscroll");
    if (btnAuto) {
      btnAuto.addEventListener("click", () => {
        this.autoscroll = !this.autoscroll;
        btnAuto.textContent = `Auto-scroll: ${this.autoscroll ? "ON" : "OFF"}`;
        btnAuto.classList.toggle("btn-primary", this.autoscroll);
      });
    }

    const btnClear = document.getElementById("btn-stream-clear");
    if (btnClear) {
      btnClear.addEventListener("click", () => {
        this.clear();
      });
    }

    // Filter pills
    const filterPills = document.querySelectorAll("#stream-filter-bar .filter-pill");
    filterPills.forEach(pill => {
      pill.addEventListener("click", () => {
        filterPills.forEach(p => p.classList.remove("active"));
        pill.classList.add("active");
        this.setFilter(pill.getAttribute("data-filter") || "all");
      });
    });
  }

  addEvent(event) {
    if (!event) return;
    this.events.push(event);
    this.totalCount++;
    if (this.countBadge) {
      this.countBadge.textContent = this.totalCount;
    }

    const card = this._createCard(event);
    if (this.feed) {
      this.feed.appendChild(card);
      this._applyFilterToCard(card, event.category);

      if (this.autoscroll) {
        this.feed.scrollTop = this.feed.scrollHeight;
      }
    }
  }

  setFilter(category) {
    this.activeFilter = category.toLowerCase();
    const cards = this.feed ? this.feed.querySelectorAll(".stream-card") : [];
    cards.forEach(card => {
      const cardCat = card.getAttribute("data-category") || "thought";
      if (this.activeFilter === "all" || cardCat.toLowerCase() === this.activeFilter) {
        card.style.display = "block";
      } else {
        card.style.display = "none";
      }
    });
  }

  _applyFilterToCard(card, category) {
    const cat = (category || "thought").toLowerCase();
    if (this.activeFilter !== "all" && cat !== this.activeFilter) {
      card.style.display = "none";
    } else {
      card.style.display = "block";
    }
  }

  _createCard(event) {
    const card = document.createElement("div");
    const category = (event.category || "thought").toLowerCase();
    card.className = `stream-card ${category}`;
    card.setAttribute("data-category", category);

    const timeStr = event.timestamp 
      ? new Date(event.timestamp * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
      : new Date().toLocaleTimeString();

    const title = this._escapeHtml(event.title || `${category.toUpperCase()} Trace`);
    const formattedBody = this._formatMarkdown(event.content || "");

    card.innerHTML = `
      <div class="stream-card-header">
        <span class="category-tag">${category}</span>
        <span class="stream-card-time">${timeStr}</span>
      </div>
      <div class="stream-card-title">${title}</div>
      <div class="stream-card-body">${formattedBody}</div>
    `;

    return card;
  }

  _escapeHtml(str) {
    if (!str) return "";
    return str
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  _formatMarkdown(text) {
    if (!text) return "";
    let safe = this._escapeHtml(text);

    // Code blocks ```code```
    safe = safe.replace(/```([\s\S]*?)```/g, '<pre style="background: rgba(0,0,0,0.4); padding: 0.5rem; border-radius: 4px; margin: 0.4rem 0; overflow-x: auto; font-family: var(--font-mono); font-size: 0.8rem;"><code>$1</code></pre>');
    
    // Inline code `code`
    safe = safe.replace(/`([^`]+)`/g, '<code style="background: rgba(255,255,255,0.08); padding: 0.1rem 0.3rem; border-radius: 3px; font-family: var(--font-mono); font-size: 0.82rem;">$1</code>');

    // Bold **text**
    safe = safe.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');

    // Italic *text*
    safe = safe.replace(/\*([^*]+)\*/g, '<em>$1</em>');

    return safe;
  }

  clear() {
    this.events = [];
    if (this.feed) {
      this.feed.innerHTML = "";
    }
  }
}
