const state = {
  file: null,
  upload: null,
  kind: null,
  currentPage: 0,
  areas: [],
  selectedRows: new Set(),
  drag: null,
  result: null,
  confirmedRows: new Set(),
};

const el = {
  fileInput: document.getElementById("fileInput"),
  fileMeta: document.getElementById("fileMeta"),
  statusPill: document.getElementById("statusPill"),
  recognizeButton: document.getElementById("recognizeButton"),
  exportButton: document.getElementById("exportButton"),
  errorBox: document.getElementById("errorBox"),
  summaryBox: document.getElementById("summaryBox"),
  previewMeta: document.getElementById("previewMeta"),
  resultMeta: document.getElementById("resultMeta"),
  emptyPreview: document.getElementById("emptyPreview"),
  emptyResult: document.getElementById("emptyResult"),
  pdfTools: document.getElementById("pdfTools"),
  xlsxTools: document.getElementById("xlsxTools"),
  pdfPreview: document.getElementById("pdfPreview"),
  xlsxPreview: document.getElementById("xlsxPreview"),
  resultTable: document.getElementById("resultTable"),
  pdfPageImage: document.getElementById("pdfPageImage"),
  selectionLayer: document.getElementById("selectionLayer"),
  pageLabel: document.getElementById("pageLabel"),
  prevPageButton: document.getElementById("prevPageButton"),
  nextPageButton: document.getElementById("nextPageButton"),
  clearAreasButton: document.getElementById("clearAreasButton"),
  selectAllRowsButton: document.getElementById("selectAllRowsButton"),
  clearRowsButton: document.getElementById("clearRowsButton"),
};

function show(node, visible) {
  node.classList.toggle("hidden", !visible);
}

function setStatus(text) {
  el.statusPill.textContent = text;
}

function setError(message) {
  el.errorBox.textContent = message || "";
  show(el.errorBox, Boolean(message));
}

async function api(path, options = {}) {
  const response = await fetch(path, options);
  if (!response.ok) {
    let detail = "Request failed";
    try {
      const data = await response.json();
      detail = data.detail || detail;
    } catch {
      detail = response.statusText || detail;
    }
    throw new Error(detail);
  }
  return response;
}

function resetUi() {
  state.upload = null;
  state.kind = null;
  state.currentPage = 0;
  state.areas = [];
  state.selectedRows = new Set();
  state.result = null;
  state.confirmedRows = new Set();
  el.recognizeButton.disabled = true;
  el.exportButton.disabled = true;
  el.previewMeta.textContent = "";
  el.resultMeta.textContent = "";
  el.summaryBox.textContent = "";
  show(el.summaryBox, false);
  show(el.pdfTools, false);
  show(el.xlsxTools, false);
  show(el.pdfPreview, false);
  show(el.xlsxPreview, false);
  show(el.resultTable, false);
  show(el.emptyPreview, true);
  show(el.emptyResult, true);
  el.xlsxPreview.innerHTML = "";
  el.resultTable.innerHTML = "";
  el.selectionLayer.innerHTML = "";
}

function tableHtml(rows, options = {}) {
  const normalized = normalizeRows(rows);
  if (!normalized.length) return '<div class="empty-state">No rows</div>';
  const cols = normalized[0].map((_, idx) => idx);
  const body = normalized
    .map((row, rowIndex) => {
      const selected = options.selectedRows?.has(rowIndex);
      const cells = cols.map((colIndex) => `<td>${escapeHtml(row[colIndex] ?? "")}</td>`).join("");
      const checkbox = options.selectable
        ? `<td class="row-check"><input type="checkbox" data-row="${rowIndex}" ${selected ? "checked" : ""}></td>`
        : "";
      return `<tr class="${selected ? "selected-row" : ""}">${checkbox}${cells}</tr>`;
    })
    .join("");
  const headCells = cols.map((_, idx) => `<th>${idx + 1}</th>`).join("");
  const headSelect = options.selectable ? '<th class="row-check"></th>' : "";
  return `<table><thead><tr>${headSelect}${headCells}</tr></thead><tbody>${body}</tbody></table>`;
}

function normalizeRows(rows) {
  const width = Math.max(0, ...rows.map((row) => row.length));
  return rows.map((row) => [...row, ...Array(width - row.length).fill("")]);
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

async function uploadFile(file) {
  resetUi();
  setError("");
  state.file = file;
  el.fileMeta.textContent = `${file.name} - ${formatBytes(file.size)}`;
  setStatus("Uploading");

  const form = new FormData();
  form.append("file", file);
  const response = await api("/api/upload", { method: "POST", body: form });
  const data = await response.json();
  state.upload = data;
  state.kind = data.kind;
  setStatus(data.kind === "pdf" ? "PDF loaded" : "XLSX loaded");
  el.recognizeButton.disabled = false;
  show(el.emptyPreview, false);

  if (data.kind === "pdf") {
    show(el.pdfTools, true);
    show(el.pdfPreview, true);
    renderPdfPage(0);
  } else {
    show(el.xlsxTools, true);
    show(el.xlsxPreview, true);
    data.rows.forEach((_, idx) => state.selectedRows.add(idx));
    renderXlsxPreview();
  }
}

function renderPdfPage(pageIndex) {
  const pages = state.upload?.pages || [];
  if (!pages.length) return;
  state.currentPage = Math.min(Math.max(pageIndex, 0), pages.length - 1);
  const page = pages[state.currentPage];
  el.pdfPageImage.src = page.image_url;
  el.pageLabel.textContent = `${state.currentPage + 1} / ${pages.length}`;
  el.previewMeta.textContent = `${state.upload.filename}`;
  el.prevPageButton.disabled = state.currentPage === 0;
  el.nextPageButton.disabled = state.currentPage >= pages.length - 1;
  renderAreas();
}

function renderAreas() {
  el.selectionLayer.innerHTML = "";
  state.areas
    .filter((area) => area.page_index === state.currentPage)
    .forEach((area) => {
      const [x0, y0, x1, y1] = area.bbox_norm;
      const box = document.createElement("div");
      box.className = "selection-box";
      box.style.left = `${x0 * 100}%`;
      box.style.top = `${y0 * 100}%`;
      box.style.width = `${(x1 - x0) * 100}%`;
      box.style.height = `${(y1 - y0) * 100}%`;
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "x";
      remove.title = "Remove area";
      remove.addEventListener("click", (event) => {
        event.stopPropagation();
        state.areas = state.areas.filter((item) => item.id !== area.id);
        renderAreas();
      });
      box.appendChild(remove);
      el.selectionLayer.appendChild(box);
    });

  if (state.drag) {
    const { x0, y0, x1, y1 } = normalizedDrag(state.drag);
    const box = document.createElement("div");
    box.className = "selection-box";
    box.style.left = `${x0 * 100}%`;
    box.style.top = `${y0 * 100}%`;
    box.style.width = `${(x1 - x0) * 100}%`;
    box.style.height = `${(y1 - y0) * 100}%`;
    el.selectionLayer.appendChild(box);
  }
}

function renderXlsxPreview() {
  el.previewMeta.textContent = `${state.upload.filename} - ${state.upload.row_count_total} rows`;
  el.xlsxPreview.innerHTML = tableHtml(state.upload.rows || [], {
    selectable: true,
    selectedRows: state.selectedRows,
  });
  el.xlsxPreview.querySelectorAll("input[data-row]").forEach((input) => {
    input.addEventListener("change", () => {
      const idx = Number(input.dataset.row);
      if (input.checked) state.selectedRows.add(idx);
      else state.selectedRows.delete(idx);
      renderXlsxPreview();
    });
  });
}

function renderResultTable() {
  const rows = state.result?.rows || [];
  el.resultTable.innerHTML = tableHtml(rows, {
    selectable: true,
    selectedRows: state.confirmedRows,
  });
  el.resultTable.querySelectorAll("input[data-row]").forEach((input) => {
    input.addEventListener("change", () => {
      const idx = Number(input.dataset.row);
      if (input.checked) state.confirmedRows.add(idx);
      else state.confirmedRows.delete(idx);
      renderResultTable();
    });
  });
}

function normPoint(event) {
  const rect = el.selectionLayer.getBoundingClientRect();
  return {
    x: Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width)),
    y: Math.min(1, Math.max(0, (event.clientY - rect.top) / rect.height)),
  };
}

function normalizedDrag(drag) {
  return {
    x0: Math.min(drag.start.x, drag.current.x),
    y0: Math.min(drag.start.y, drag.current.y),
    x1: Math.max(drag.start.x, drag.current.x),
    y1: Math.max(drag.start.y, drag.current.y),
  };
}

function currentPayload() {
  if (!state.upload?.file_id) throw new Error("Upload a file first");
  if (state.kind === "pdf") {
    if (!state.areas.length) throw new Error("Select a specification area");
    return {
      file_id: state.upload.file_id,
      areas: state.areas.map(({ id, ...area }) => area),
    };
  }
  if (!state.selectedRows.size) throw new Error("Select rows for export");
  return {
    file_id: state.upload.file_id,
    selected_rows: [...state.selectedRows].sort((a, b) => a - b),
  };
}

function exportPayload() {
  if (state.result && state.confirmedRows.size) {
    const rows = [...state.confirmedRows]
      .sort((a, b) => a - b)
      .map((idx) => state.result.rows[idx])
      .filter(Boolean);
    return { file_id: state.upload.file_id, rows };
  }
  return currentPayload();
}

async function recognize() {
  setError("");
  setStatus("Recognizing");
  const response = await api("/api/recognize", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(exportPayload()),
  });
  const result = await response.json();
  state.result = result;
  state.confirmedRows = new Set((result.rows || []).map((_, idx) => idx));
  renderResultTable();
  show(el.resultTable, true);
  show(el.emptyResult, false);
  const cache = result.meta?.cache_hit ? "cache" : "fresh";
  el.resultMeta.textContent = `${result.summary.rows} rows - ${result.summary.columns} cols - ${result.meta?.elapsed_ms ?? 0} ms`;
  el.summaryBox.textContent = `Rows: ${result.summary.rows}. Columns: ${result.summary.columns}. Source: ${result.meta?.source || state.kind}. Mode: ${cache}.`;
  if (result.warnings?.length) {
    el.summaryBox.textContent += ` Warnings: ${result.warnings.join("; ")}`;
  }
  show(el.summaryBox, true);
  el.exportButton.disabled = false;
  setStatus("Result ready");
}

async function exportExcel() {
  setError("");
  const response = await api("/api/export", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(exportPayload()),
  });
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  const base = state.file?.name?.replace(/\.[^.]+$/, "") || "specification";
  link.href = url;
  link.download = `${base}_selected.xlsx`;
  link.click();
  URL.revokeObjectURL(url);
}

function formatBytes(size) {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

el.fileInput.addEventListener("change", async () => {
  const file = el.fileInput.files?.[0];
  if (!file) return;
  try {
    await uploadFile(file);
  } catch (error) {
    setStatus("Error");
    setError(error.message);
  }
});

el.recognizeButton.addEventListener("click", async () => {
  try {
    await recognize();
  } catch (error) {
    setStatus("Error");
    setError(error.message);
  }
});

el.exportButton.addEventListener("click", async () => {
  try {
    await exportExcel();
  } catch (error) {
    setStatus("Error");
    setError(error.message);
  }
});

el.prevPageButton.addEventListener("click", () => renderPdfPage(state.currentPage - 1));
el.nextPageButton.addEventListener("click", () => renderPdfPage(state.currentPage + 1));
el.clearAreasButton.addEventListener("click", () => {
  state.areas = [];
  renderAreas();
});

el.selectAllRowsButton.addEventListener("click", () => {
  (state.upload?.rows || []).forEach((_, idx) => state.selectedRows.add(idx));
  renderXlsxPreview();
});

el.clearRowsButton.addEventListener("click", () => {
  state.selectedRows = new Set();
  renderXlsxPreview();
});

el.selectionLayer.addEventListener("mousedown", (event) => {
  if (state.kind !== "pdf") return;
  state.drag = { start: normPoint(event), current: normPoint(event) };
  renderAreas();
});

el.selectionLayer.addEventListener("mousemove", (event) => {
  if (!state.drag) return;
  state.drag.current = normPoint(event);
  renderAreas();
});

el.selectionLayer.addEventListener("mouseup", () => {
  if (!state.drag) return;
  const { x0, y0, x1, y1 } = normalizedDrag(state.drag);
  state.drag = null;
  if (x1 - x0 >= 0.01 && y1 - y0 >= 0.01) {
    state.areas.push({
      id: crypto.randomUUID ? crypto.randomUUID() : `area_${Date.now()}`,
      page_index: state.currentPage,
      bbox_norm: [x0, y0, x1, y1],
      kind: "table",
    });
  }
  renderAreas();
});

el.selectionLayer.addEventListener("mouseleave", () => {
  state.drag = null;
  renderAreas();
});
