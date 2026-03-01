const tableList = document.getElementById("table-list");
const tableTitle = document.getElementById("table-title");
const tableContent = document.getElementById("table-content");
const addForm = document.getElementById("add-form");
const addFields = document.getElementById("add-fields");
const addRowBtn = document.getElementById("add-row-btn");
const refreshBtn = document.getElementById("refresh-btn");

let currentTable = null;
let currentSchema = null;
let currentPk = null;

loadTables();

// --- Tables ---

async function loadTables() {
    const resp = await fetch("/api/db/tables");
    const data = await resp.json();
    tableList.innerHTML = "";
    data.tables.forEach((t) => {
        const li = document.createElement("li");
        li.className = "sidebar-item" + (t === currentTable ? " active" : "");
        li.textContent = t;
        li.onclick = () => selectTable(t);
        tableList.appendChild(li);
    });
}

async function selectTable(name) {
    currentTable = name;
    addForm.classList.remove("visible");
    await loadTables();
    await refreshTable();
}

async function refreshTable() {
    if (!currentTable) return;
    const resp = await fetch(`/api/db/tables/${currentTable}`);
    const data = await resp.json();

    if (data.error) {
        tableContent.innerHTML = `<div class="empty-state">${data.error}</div>`;
        return;
    }

    currentSchema = data.schema;
    currentPk = data.pk_column;
    tableTitle.textContent = currentTable;
    addRowBtn.style.display = "";
    refreshBtn.style.display = "";

    renderTable(data.schema, data.rows);
    buildAddForm(data.schema);
}

// --- Render ---

function renderTable(schema, rows) {
    if (!rows.length) {
        tableContent.innerHTML = '<div class="empty-state">No rows</div>';
        return;
    }
    const cols = schema.map((c) => c.name);
    let html = '<table class="db-table"><thead><tr>';
    cols.forEach((c) => (html += `<th>${esc(c)}</th>`));
    html += "<th>Actions</th></tr></thead><tbody>";

    rows.forEach((row) => {
        const pk = row[currentPk];
        html += `<tr data-pk="${esc(String(pk))}">`;
        cols.forEach((c) => {
            html += `<td data-col="${esc(c)}">${esc(String(row[c] ?? ""))}</td>`;
        });
        html += `<td class="db-actions">
            <button class="btn btn-sm" onclick="editRow(this)">Edit</button>
            <button class="btn btn-sm btn-danger" onclick="deleteRow('${esc(String(pk))}')">Del</button>
        </td></tr>`;
    });
    html += "</tbody></table>";
    tableContent.innerHTML = html;
}

// --- Add Row ---

function toggleAddForm() {
    addForm.classList.toggle("visible");
}

function buildAddForm(schema) {
    addFields.innerHTML = "";
    schema.forEach((col) => {
        if (col.pk) return; // skip autoincrement PK
        const div = document.createElement("div");
        div.className = "form-field";
        div.innerHTML = `<label>${esc(col.name)} (${esc(col.type)})</label><input name="${esc(col.name)}" placeholder="${esc(col.name)}">`;
        addFields.appendChild(div);
    });
}

async function submitNewRow() {
    const inputs = addFields.querySelectorAll("input");
    const data = {};
    inputs.forEach((inp) => {
        if (inp.value !== "") data[inp.name] = inp.value;
    });
    const resp = await fetch(`/api/db/tables/${currentTable}/rows`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ data }),
    });
    const result = await resp.json();
    if (result.error) {
        alert("Error: " + result.error);
    } else {
        addForm.classList.remove("visible");
        await refreshTable();
    }
}

// --- Edit Row ---

function editRow(btn) {
    const tr = btn.closest("tr");
    const pk = tr.dataset.pk;
    const cells = tr.querySelectorAll("td[data-col]");

    cells.forEach((td) => {
        const col = td.dataset.col;
        const val = td.textContent;
        td.innerHTML = `<input value="${esc(val)}" data-col="${esc(col)}">`;
    });

    const actionsCell = tr.querySelector(".db-actions");
    actionsCell.innerHTML = `
        <button class="btn btn-sm" onclick="saveRow(this, '${esc(pk)}')">Save</button>
        <button class="btn btn-sm btn-danger" onclick="refreshTable()">Cancel</button>
    `;
}

async function saveRow(btn, pk) {
    const tr = btn.closest("tr");
    const inputs = tr.querySelectorAll("input[data-col]");
    const data = {};
    inputs.forEach((inp) => {
        data[inp.dataset.col] = inp.value;
    });

    const resp = await fetch(`/api/db/tables/${currentTable}/rows/${encodeURIComponent(pk)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ data }),
    });
    const result = await resp.json();
    if (result.error) {
        alert("Error: " + result.error);
    } else {
        await refreshTable();
    }
}

// --- Delete Row ---

async function deleteRow(pk) {
    if (!confirm("Delete this row?")) return;
    const resp = await fetch(`/api/db/tables/${currentTable}/rows/${encodeURIComponent(pk)}`, {
        method: "DELETE",
    });
    const result = await resp.json();
    if (result.error) {
        alert("Error: " + result.error);
    } else {
        await refreshTable();
    }
}

// --- Util ---

function esc(s) {
    const d = document.createElement("div");
    d.textContent = s;
    return d.innerHTML;
}
