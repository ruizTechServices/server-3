const chatContainer = document.getElementById("chat-container");
const userInput = document.getElementById("user-input");
const sendBtn = document.getElementById("send-btn");
const convList = document.getElementById("conv-list");
const providerSelect = document.getElementById("provider-select");

let currentConversationId = null;

// --- Init ---
loadProviders();
loadConversations();

userInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
    }
});

// --- Providers ---

async function loadProviders() {
    const resp = await fetch("/api/providers");
    const data = await resp.json();
    providerSelect.innerHTML = "";
    data.providers.forEach((p) => {
        const opt = document.createElement("option");
        opt.value = p.id;
        opt.textContent = p.name;
        providerSelect.appendChild(opt);
    });
}

// --- Conversations ---

async function loadConversations() {
    const resp = await fetch("/api/conversations");
    const data = await resp.json();
    convList.innerHTML = "";
    data.conversations.forEach((c) => {
        const li = document.createElement("li");
        li.className = "sidebar-item" + (c.id === currentConversationId ? " active" : "");
        li.innerHTML = `
            <span onclick="selectConversation(${c.id})">${escapeHtml(c.title)}</span>
            <button class="delete-btn" onclick="event.stopPropagation(); deleteConversation(${c.id})">X</button>
        `;
        convList.appendChild(li);
    });
}

async function newConversation() {
    const resp = await fetch("/api/conversations", { method: "POST" });
    const data = await resp.json();
    currentConversationId = data.conversation.id;
    chatContainer.innerHTML = "";
    await loadConversations();
    userInput.focus();
}

async function selectConversation(id) {
    currentConversationId = id;
    await loadConversations();

    const resp = await fetch(`/api/conversations/${id}/messages`);
    const data = await resp.json();
    chatContainer.innerHTML = "";
    data.messages.forEach((m) => renderMessage(m));
    chatContainer.scrollTop = chatContainer.scrollHeight;
    userInput.focus();
}

async function deleteConversation(id) {
    if (!confirm("Delete this conversation?")) return;
    await fetch(`/api/conversations/${id}`, { method: "DELETE" });
    if (currentConversationId === id) {
        currentConversationId = null;
        chatContainer.innerHTML = "";
    }
    await loadConversations();
}

// --- Messages ---

function renderMessage(msg) {
    const div = document.createElement("div");
    div.className = "message " + (msg.role === "user" ? "user-msg" : "bot-msg");

    const contentDiv = document.createElement("div");
    contentDiv.textContent = msg.content;
    div.appendChild(contentDiv);

    if (msg.role === "assistant" && msg.thinking) {
        const details = document.createElement("details");
        details.className = "thinking-dropdown";
        const summary = document.createElement("summary");
        summary.textContent = "Show Thinking";
        const thinkDiv = document.createElement("div");
        thinkDiv.className = "thinking-content";
        thinkDiv.textContent = msg.thinking;
        details.appendChild(summary);
        details.appendChild(thinkDiv);
        div.appendChild(details);
    }

    chatContainer.appendChild(div);
}

async function sendMessage() {
    const text = userInput.value.trim();
    if (!text) return;

    userInput.value = "";
    renderMessage({ role: "user", content: text });
    chatContainer.scrollTop = chatContainer.scrollHeight;

    sendBtn.disabled = true;
    const typing = document.createElement("div");
    typing.className = "typing";
    typing.textContent = "Thinking...";
    chatContainer.appendChild(typing);
    chatContainer.scrollTop = chatContainer.scrollHeight;

    try {
        const resp = await fetch("/api/chat", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                conversation_id: currentConversationId,
                message: text,
                provider: providerSelect.value,
            }),
        });
        const data = await resp.json();
        typing.remove();

        if (data.error) {
            renderMessage({ role: "assistant", content: "Error: " + data.error });
        } else {
            // Update conversation ID if new
            if (!currentConversationId) {
                currentConversationId = data.conversation_id;
            }
            renderMessage(data.message);
            await loadConversations();
        }
    } catch (err) {
        typing.remove();
        renderMessage({ role: "assistant", content: "Error: " + err.message });
    }
    chatContainer.scrollTop = chatContainer.scrollHeight;
    sendBtn.disabled = false;
    userInput.focus();
}

// --- Util ---

function escapeHtml(text) {
    const d = document.createElement("div");
    d.textContent = text;
    return d.innerHTML;
}
