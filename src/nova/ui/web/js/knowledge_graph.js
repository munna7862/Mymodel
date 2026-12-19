/**
 * Project NOVA 2.0 - 2D Cognitive Knowledge Graph Renderer
 * Interactive force-directed canvas graph with physics simulation, zoom/pan, search, and node inspector.
 */

export class CognitiveKnowledgeGraph {
  constructor(canvasId = "graph-canvas") {
    this.canvas = document.getElementById(canvasId);
    this.ctx = this.canvas ? this.canvas.getContext("2d") : null;
    this.nodes = [];
    this.edges = [];
    this.selectedNode = null;
    this.hoveredNode = null;
    this.draggedNode = null;
    this.searchQuery = "";

    // Camera transform
    this.scale = 1.0;
    this.panX = 0;
    this.panY = 0;
    this.isPanning = false;
    this.lastMouseX = 0;
    this.lastMouseY = 0;

    // Simulation params
    this.repulsion = 1800;
    this.springLength = 110;
    this.springK = 0.04;
    this.damping = 0.85;
    this.centerGravity = 0.02;

    this.isRunning = true;
    this._initCanvas();
    this._bindEvents();
  }

  _initCanvas() {
    if (!this.canvas) return;
    this._resizeCanvas();
    window.addEventListener("resize", () => this._resizeCanvas());
    this._startSimulation();
  }

  _resizeCanvas() {
    if (!this.canvas) return;
    const parent = this.canvas.parentElement;
    if (parent) {
      this.canvas.width = parent.clientWidth;
      this.canvas.height = parent.clientHeight;
      this.panX = this.canvas.width / 2;
      this.panY = this.canvas.height / 2;
    }
  }

  loadData(nodes, edges) {
    const existingPos = new Map(this.nodes.map(n => [n.id, { x: n.x, y: n.y }]));

    this.nodes = nodes.map((n, i) => {
      const prev = existingPos.get(n.id);
      const angle = (i / Math.max(1, nodes.length)) * Math.PI * 2;
      const radius = 120 + Math.random() * 80;
      return {
        id: n.id,
        label: n.label || n.id,
        entity_type: n.entity_type || "concept",
        confidence: n.confidence,
        attributes: n.attributes || {},
        x: prev ? prev.x : Math.cos(angle) * radius,
        y: prev ? prev.y : Math.sin(angle) * radius,
        vx: 0,
        vy: 0,
        radius: n.id === "nova_core" ? 24 : 16,
        color: this._getNodeColor(n.entity_type),
      };
    });

    const nodeMap = new Map(this.nodes.map(n => [n.id, n]));
    this.edges = edges
      .map(e => {
        const src = nodeMap.get(e.source);
        const tgt = nodeMap.get(e.target);
        if (src && tgt) {
          return {
            source: src,
            target: tgt,
            relation: e.relation || "related_to",
            weight: e.weight || 1.0,
          };
        }
        return null;
      })
      .filter(Boolean);

    const countBadge = document.getElementById("graph-node-count");
    if (countBadge) {
      countBadge.textContent = this.nodes.length;
    }
  }

  _getNodeColor(type) {
    switch ((type || "").toLowerCase()) {
      case "agent":
      case "system":
        return "#38bdf8"; // cyan
      case "metacognition":
      case "memory":
        return "#a855f7"; // purple
      case "security":
      case "guard":
        return "#10b981"; // emerald
      case "learning":
      case "tool":
      case "hardware":
        return "#f59e0b"; // amber
      default:
        return "#64748b"; // muted
    }
  }

  _bindEvents() {
    if (!this.canvas) return;

    this.canvas.addEventListener("mousedown", e => {
      const rect = this.canvas.getBoundingClientRect();
      const mx = (e.clientX - rect.left - this.panX) / this.scale;
      const my = (e.clientY - rect.top - this.panY) / this.scale;

      const hit = this._findNodeAt(mx, my);
      if (hit) {
        this.draggedNode = hit;
        this.selectedNode = hit;
        this._showInspector(hit);
      } else {
        this.isPanning = true;
        this.lastMouseX = e.clientX;
        this.lastMouseY = e.clientY;
      }
    });

    window.addEventListener("mousemove", e => {
      if (this.draggedNode && this.canvas) {
        const rect = this.canvas.getBoundingClientRect();
        this.draggedNode.x = (e.clientX - rect.left - this.panX) / this.scale;
        this.draggedNode.y = (e.clientY - rect.top - this.panY) / this.scale;
        this.draggedNode.vx = 0;
        this.draggedNode.vy = 0;
      } else if (this.isPanning) {
        this.panX += e.clientX - this.lastMouseX;
        this.panY += e.clientY - this.lastMouseY;
        this.lastMouseX = e.clientX;
        this.lastMouseY = e.clientY;
      } else if (this.canvas) {
        const rect = this.canvas.getBoundingClientRect();
        const mx = (e.clientX - rect.left - this.panX) / this.scale;
        const my = (e.clientY - rect.top - this.panY) / this.scale;
        this.hoveredNode = this._findNodeAt(mx, my);
        this.canvas.style.cursor = this.hoveredNode ? "pointer" : "grab";
      }
    });

    window.addEventListener("mouseup", () => {
      this.draggedNode = null;
      this.isPanning = false;
    });

    this.canvas.addEventListener("wheel", e => {
      e.preventDefault();
      const zoomFactor = e.deltaY < 0 ? 1.1 : 0.9;
      this.scale = Math.max(0.3, Math.min(3.0, this.scale * zoomFactor));
    }, { passive: false });

    // Buttons
    const btnZoomIn = document.getElementById("btn-graph-zoom-in");
    if (btnZoomIn) btnZoomIn.addEventListener("click", () => { this.scale = Math.min(3.0, this.scale * 1.2); });

    const btnZoomOut = document.getElementById("btn-graph-zoom-out");
    if (btnZoomOut) btnZoomOut.addEventListener("click", () => { this.scale = Math.max(0.3, this.scale / 1.2); });

    const btnFit = document.getElementById("btn-graph-fit");
    if (btnFit) btnFit.addEventListener("click", () => this.fitView());

    const btnReset = document.getElementById("btn-graph-reset");
    if (btnReset) btnReset.addEventListener("click", () => this.fitView());

    const btnCloseInsp = document.getElementById("btn-close-inspector");
    if (btnCloseInsp) {
      btnCloseInsp.addEventListener("click", () => {
        const modal = document.getElementById("node-inspector-modal");
        if (modal) modal.style.display = "none";
        this.selectedNode = null;
      });
    }

    const searchInput = document.getElementById("input-graph-search");
    if (searchInput) {
      searchInput.addEventListener("input", (e) => {
        this.searchQuery = e.target.value.toLowerCase().trim();
      });
    }
  }

  _findNodeAt(x, y) {
    for (let i = this.nodes.length - 1; i >= 0; i--) {
      const n = this.nodes[i];
      const dx = n.x - x;
      const dy = n.y - y;
      if (dx * dx + dy * dy <= (n.radius + 6) * (n.radius + 6)) {
        return n;
      }
    }
    return null;
  }

  _showInspector(node) {
    const modal = document.getElementById("node-inspector-modal");
    if (!modal) return;

    modal.style.display = "block";
    document.getElementById("inspector-node-label").textContent = node.label;
    document.getElementById("inspector-node-type").textContent = node.entity_type;
    document.getElementById("inspector-node-confidence").textContent = node.confidence == null ? "Unknown" : `${Math.round(node.confidence * 100)}%`;
    document.getElementById("inspector-node-id").textContent = node.id;

    const attrsDiv = document.getElementById("inspector-node-attrs");
    if (attrsDiv) {
      const pre = document.createElement("pre");
      pre.textContent = JSON.stringify(node.attributes, null, 2);
      attrsDiv.replaceChildren(pre);
    }
  }

  fitView() {
    this.scale = 1.0;
    if (this.canvas) {
      this.panX = this.canvas.width / 2;
      this.panY = this.canvas.height / 2;
    }
  }

  _startSimulation() {
    const loop = () => {
      this._updatePhysics();
      this._render();
      if (this.isRunning) {
        requestAnimationFrame(loop);
      }
    };
    requestAnimationFrame(loop);
  }

  _updatePhysics() {
    // 1. Repulsion between all node pairs
    for (let i = 0; i < this.nodes.length; i++) {
      for (let j = i + 1; j < this.nodes.length; j++) {
        const a = this.nodes[i];
        const b = this.nodes[j];
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const dist = Math.sqrt(dx * dx + dy * dy) || 1;
        const force = (this.repulsion / (dist * dist));
        const fx = (dx / dist) * force;
        const fy = (dy / dist) * force;

        if (a !== this.draggedNode) {
          a.vx -= fx;
          a.vy -= fy;
        }
        if (b !== this.draggedNode) {
          b.vx += fx;
          b.vy += fy;
        }
      }
    }

    // 2. Spring force along edges
    for (const e of this.edges) {
      const a = e.source;
      const b = e.target;
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const dist = Math.sqrt(dx * dx + dy * dy) || 1;
      const diff = dist - this.springLength;
      const force = diff * this.springK * e.weight;
      const fx = (dx / dist) * force;
      const fy = (dy / dist) * force;

      if (a !== this.draggedNode) {
        a.vx += fx;
        a.vy += fy;
      }
      if (b !== this.draggedNode) {
        b.vx -= fx;
        b.vy -= fy;
      }
    }

    // 3. Center gravity and position integration
    for (const n of this.nodes) {
      if (n === this.draggedNode) continue;
      n.vx -= n.x * this.centerGravity;
      n.vy -= n.y * this.centerGravity;

      n.vx *= this.damping;
      n.vy *= this.damping;

      n.x += n.vx;
      n.y += n.vy;
    }
  }

  _render() {
    if (!this.ctx || !this.canvas) return;
    const ctx = this.ctx;
    ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);

    ctx.save();
    ctx.translate(this.panX, this.panY);
    ctx.scale(this.scale, this.scale);

    // Draw Edges
    for (const e of this.edges) {
      ctx.beginPath();
      ctx.moveTo(e.source.x, e.source.y);
      ctx.lineTo(e.target.x, e.target.y);
      ctx.strokeStyle = "rgba(255, 255, 255, 0.12)";
      ctx.lineWidth = 1.5;
      ctx.stroke();

      // Draw relation label
      const midX = (e.source.x + e.target.x) / 2;
      const midY = (e.source.y + e.target.y) / 2;
      ctx.fillStyle = "rgba(148, 163, 184, 0.6)";
      ctx.font = "9px 'JetBrains Mono', monospace";
      ctx.textAlign = "center";
      ctx.fillText(e.relation, midX, midY - 3);
    }

    // Draw Nodes
    for (const n of this.nodes) {
      const isMatched = !this.searchQuery || n.label.toLowerCase().includes(this.searchQuery) || n.id.toLowerCase().includes(this.searchQuery);
      const isSelected = n === this.selectedNode;
      const isHovered = n === this.hoveredNode;

      ctx.save();
      ctx.beginPath();
      ctx.arc(n.x, n.y, n.radius, 0, Math.PI * 2);
      ctx.fillStyle = isMatched ? n.color : "rgba(100, 116, 139, 0.3)";
      ctx.fill();

      // Glow / border for active / selected / hovered
      if (isSelected || isHovered) {
        ctx.strokeStyle = "#fff";
        ctx.lineWidth = 3;
        ctx.shadowColor = n.color;
        ctx.shadowBlur = 15;
        ctx.stroke();
      } else if (isMatched && this.searchQuery) {
        ctx.strokeStyle = "#38bdf8";
        ctx.lineWidth = 2.5;
        ctx.shadowColor = "#38bdf8";
        ctx.shadowBlur = 12;
        ctx.stroke();
      } else {
        ctx.strokeStyle = "rgba(255, 255, 255, 0.25)";
        ctx.lineWidth = 1;
        ctx.stroke();
      }
      ctx.restore();

      // Node label text
      ctx.fillStyle = isMatched ? "#f8fafc" : "rgba(148, 163, 184, 0.4)";
      ctx.font = `${n.id === "nova_core" ? "bold 12px" : "10px"} 'Inter', sans-serif`;
      ctx.textAlign = "center";
      ctx.fillText(n.label, n.x, n.y + n.radius + 14);
    }

    ctx.restore();
  }
}
