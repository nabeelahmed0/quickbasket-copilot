(() => {
  "use strict";

  const els = {
    loginView: document.getElementById("login-view"),
    appView: document.getElementById("app-view"),
    loginForm: document.getElementById("login-form"),
    customerId: document.getElementById("customer-id"),
    last4: document.getElementById("last4"),
    loginButton: document.getElementById("login-button"),
    loginError: document.getElementById("login-error"),
    customerLabel: document.getElementById("customer-label"),
    myTicketsButton: document.getElementById("my-tickets-button"),
    newChatButton: document.getElementById("new-chat-button"),
    logoutButton: document.getElementById("logout-button"),
    chatPanel: document.getElementById("chat-panel"),
    conversation: document.getElementById("conversation"),
    typingNote: document.getElementById("typing-note"),
    messageForm: document.getElementById("message-form"),
    messageInput: document.getElementById("message-input"),
    sendButton: document.getElementById("send-button"),
    talkButton: document.getElementById("talk-button"),
    ticketsPanel: document.getElementById("tickets-panel"),
    backToChatButton: document.getElementById("back-to-chat-button"),
    ticketsList: document.getElementById("tickets-list"),
    ticketsEmpty: document.getElementById("tickets-empty"),
    ticketsError: document.getElementById("tickets-error"),
  };

  const state = {
    token: null,
    customer: null,
    chatId: null,
    messages: [],
    pending: false,
    sessionVersion: 0,
    chatCounter: 0,
  };

  function generateChatId() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return `chat-${window.crypto.randomUUID()}`;
    }
    state.chatCounter += 1;
    return `chat-${Date.now()}-${state.chatCounter}`;
  }

  function safeErrorMessage(error) {
    if (error && typeof error.message === "string" && error.message.trim()) {
      return error.message.trim();
    }
    return "Something went wrong. Please try again.";
  }

  function showLoginError(message) {
    els.loginError.textContent = message;
    els.loginError.hidden = false;
  }

  function hideLoginError() {
    els.loginError.textContent = "";
    els.loginError.hidden = true;
  }

  function showTicketsError(message) {
    els.ticketsError.textContent = message;
    els.ticketsError.hidden = false;
  }

  function hideTicketsError() {
    els.ticketsError.textContent = "";
    els.ticketsError.hidden = true;
  }

  function showChatPanel() {
    els.chatPanel.hidden = false;
    els.ticketsPanel.hidden = true;
  }

  function showTicketsPanel() {
    els.chatPanel.hidden = true;
    els.ticketsPanel.hidden = false;
  }

  function showLoginView() {
    els.appView.hidden = true;
    els.loginView.hidden = false;
  }

  function showAppView() {
    els.loginView.hidden = true;
    els.appView.hidden = false;
  }

  function setPendingUI(pending) {
    els.typingNote.hidden = !pending;
    els.sendButton.disabled = pending;
    els.talkButton.disabled = pending;
    els.newChatButton.disabled = pending;
  }

  function resetClientState() {
    state.sessionVersion += 1;
    state.token = null;
    state.customer = null;
    state.chatId = null;
    state.messages = [];
    state.pending = false;
    els.customerLabel.textContent = "";
    els.conversation.replaceChildren();
    setPendingUI(false);
    resetTicketsView();
  }

  function resetTicketsView() {
    els.ticketsList.replaceChildren();
    els.ticketsEmpty.hidden = true;
    hideTicketsError();
  }

  function returnToLogin(message) {
    resetClientState();
    showLoginView();
    if (message) {
      showLoginError(message);
    } else {
      hideLoginError();
    }
    els.last4.value = "";
    els.customerId.focus();
  }

  function parseErrorDetail(data, status) {
    if (data && typeof data.detail === "string" && data.detail.trim()) {
      return data.detail.trim();
    }
    if (status === 401) {
      return "Your session has ended. Please log in again.";
    }
    if (status === 429) {
      return "Too many requests. Please wait a moment and try again.";
    }
    return "Something went wrong. Please try again.";
  }

  async function apiRequest(path, options = {}) {
    const method = options.method || "GET";
    const useAuth = options.auth !== false;
    const headers = { Accept: "application/json" };
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    if (useAuth && state.token) {
      headers.Authorization = `Bearer ${state.token}`;
    }
    let response;
    try {
      response = await fetch(path, {
        method,
        headers,
        body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
        credentials: "same-origin",
      });
    } catch (_error) {
      const networkError = new Error("Cannot reach QuickBasket right now. Please try again.");
      networkError.status = 0;
      throw networkError;
    }
    let data = null;
    try {
      data = await response.json();
    } catch (_error) {
      data = null;
    }
    if (!response.ok) {
      if (response.status === 401 && useAuth && state.token) {
        returnToLogin("Your session has ended. Please log in again.");
      }
      const apiError = new Error(parseErrorDetail(data, response.status));
      apiError.status = response.status;
      throw apiError;
    }
    return data;
  }

  function startSession(data) {
    state.sessionVersion += 1;
    state.token = String(data.token);
    state.customer = {
      customer_id: String(data.customer_id || ""),
      name: String(data.name || ""),
    };
    state.chatId = generateChatId();
    state.messages = [];
    state.pending = false;
    hideLoginError();
    const name = state.customer.name;
    const id = state.customer.customer_id;
    els.customerLabel.textContent = name && id ? `${name} (${id})` : id || name;
    els.last4.value = "";
    els.messageInput.value = "";
    resetTicketsView();
    setPendingUI(false);
    renderConversation();
    showChatPanel();
    showAppView();
    els.messageInput.focus();
  }

  async function handleLogin(event) {
    event.preventDefault();
    hideLoginError();
    const customerId = els.customerId.value.trim();
    const last4 = els.last4.value.trim();
    els.loginButton.disabled = true;
    try {
      const data = await apiRequest("/api/login", {
        method: "POST",
        auth: false,
        body: { customer_id: customerId, last4 },
      });
      if (!data || typeof data.token !== "string" || !data.token) {
        throw new Error("Login response was incomplete. Please try again.");
      }
      startSession(data);
    } catch (error) {
      showLoginError(safeErrorMessage(error));
    } finally {
      els.loginButton.disabled = false;
    }
  }

  function renderSources(sources) {
    const sourceBox = document.createElement("div");
    sourceBox.className = "sources";
    const label = document.createElement("span");
    label.className = "source-label";
    label.textContent = "Sources: ";
    sourceBox.appendChild(label);
    sources.forEach((source, index) => {
      if (index > 0) {
        sourceBox.appendChild(document.createTextNode("; "));
      }
      const item = document.createElement("span");
      item.textContent = String(source);
      sourceBox.appendChild(item);
    });
    return sourceBox;
  }

  function createTicketBadge(ticket) {
    const badge = document.createElement("div");
    badge.className = "ticket-badge";
    const ticketId = String(ticket.ticket_id || "");
    const status = String(ticket.status || "");
    badge.textContent = `Ticket ${ticketId} · ${status}`;
    return badge;
  }

  function renderConversation() {
    const fragment = document.createDocumentFragment();
    state.messages.forEach((message) => {
      const bubble = document.createElement("article");
      bubble.className = `message ${message.role}`;
      bubble.dataset.role = message.role;

      const text = document.createElement("p");
      text.className = "message-text";
      text.textContent = String(message.text || "");
      bubble.appendChild(text);

      if (
        message.role === "assistant" &&
        Array.isArray(message.sources) &&
        message.sources.length > 0
      ) {
        bubble.appendChild(renderSources(message.sources));
      }

      if (message.ticket && message.ticket.ticket_id) {
        bubble.appendChild(createTicketBadge(message.ticket));
      }

      fragment.appendChild(bubble);
    });
    els.conversation.replaceChildren(fragment);
    els.conversation.scrollTop = els.conversation.scrollHeight;
  }

  function appendMessage(message) {
    state.messages.push(message);
    renderConversation();
  }

  function normaliseSources(data) {
    if (!data || !Array.isArray(data.sources)) {
      return [];
    }
    return data.sources.filter((source) => typeof source === "string" && source.trim());
  }

  function normaliseTicket(data) {
    if (!data || typeof data.ticket !== "object" || data.ticket === null) {
      return null;
    }
    const ticketId = data.ticket.ticket_id;
    if (!ticketId) {
      return null;
    }
    return {
      ticket_id: String(ticketId),
      status: String(data.ticket.status || "open"),
    };
  }

  async function sendMessage(rawText) {
    const text = String(rawText || "").trim();
    if (!text || state.pending || !state.token) {
      return;
    }
    const sessionVersion = state.sessionVersion;
    const chatId = state.chatId;
    state.pending = true;
    appendMessage({ role: "user", text });
    setPendingUI(true);
    try {
      const data = await apiRequest("/api/chat", {
        method: "POST",
        body: { chat_id: chatId, message: text },
      });
      if (sessionVersion !== state.sessionVersion || chatId !== state.chatId) {
        return;
      }
      appendMessage({
        role: "assistant",
        text: data && typeof data.reply === "string" ? data.reply : "The assistant did not send a reply.",
        sources: normaliseSources(data),
        ticket: normaliseTicket(data),
      });
    } catch (error) {
      if (sessionVersion !== state.sessionVersion || chatId !== state.chatId) {
        return;
      }
      if (error && error.status === 401) {
        return;
      }
      appendMessage({
        role: "assistant",
        text: `Sorry, ${safeErrorMessage(error)}`,
        sources: [],
        ticket: null,
      });
    } finally {
      if (sessionVersion === state.sessionVersion) {
        state.pending = false;
        if (chatId === state.chatId) {
          renderConversation();
        }
        setPendingUI(false);
      }
    }
  }

  function handleMessageSubmit(event) {
    event.preventDefault();
    if (state.pending) {
      return;
    }
    const text = els.messageInput.value.trim();
    if (!text) {
      return;
    }
    els.messageInput.value = "";
    void sendMessage(text);
  }

  function handleTalkToPerson() {
    if (state.pending) {
      return;
    }
    void sendMessage("I want to talk to a person");
  }

  function handleNewChat() {
    if (state.pending || !state.token) {
      return;
    }
    state.sessionVersion += 1;
    state.chatId = generateChatId();
    state.messages = [];
    state.pending = false;
    setPendingUI(false);
    renderConversation();
    showChatPanel();
    els.messageInput.value = "";
    els.messageInput.focus();
  }

  async function handleLogout() {
    const token = state.token;
    returnToLogin();
    if (!token) {
      return;
    }
    try {
      await fetch("/api/logout", {
        method: "POST",
        headers: {
          Accept: "application/json",
          Authorization: `Bearer ${token}`,
        },
        credentials: "same-origin",
      });
    } catch (_error) {
      // The local session is already cleared even if the network request fails.
    }
  }

  function renderTickets(tickets) {
    els.ticketsList.replaceChildren();
    hideTicketsError();
    if (!Array.isArray(tickets) || tickets.length === 0) {
      els.ticketsEmpty.hidden = false;
      return;
    }
    els.ticketsEmpty.hidden = true;
    const fragment = document.createDocumentFragment();
    tickets.forEach((ticket) => {
      const card = document.createElement("article");
      card.className = "ticket-card";

      const top = document.createElement("div");
      top.className = "ticket-card-top";
      const title = document.createElement("h3");
      title.textContent = String(ticket.ticket_id || "");
      const status = document.createElement("span");
      status.className = "ticket-status";
      status.textContent = String(ticket.status || "");
      top.appendChild(title);
      top.appendChild(status);
      card.appendChild(top);

      if (ticket.summary) {
        const summary = document.createElement("p");
        summary.textContent = String(ticket.summary);
        card.appendChild(summary);
      }
      if (ticket.order_id) {
        const order = document.createElement("p");
        order.className = "ticket-meta";
        order.textContent = `Order ${String(ticket.order_id)}`;
        card.appendChild(order);
      }

      const reply = document.createElement("p");
      reply.className = "staff-reply";
      reply.textContent = ticket.staff_reply
        ? `Staff reply: ${String(ticket.staff_reply)}`
        : "Staff reply: No staff reply yet.";
      card.appendChild(reply);
      fragment.appendChild(card);
    });
    els.ticketsList.appendChild(fragment);
  }

  async function loadTickets() {
    if (!state.token) {
      return;
    }
    const sessionVersion = state.sessionVersion;
    showTicketsPanel();
    els.ticketsList.replaceChildren();
    els.ticketsEmpty.hidden = true;
    hideTicketsError();
    try {
      const data = await apiRequest("/api/tickets", { method: "GET" });
      if (sessionVersion !== state.sessionVersion) {
        return;
      }
      renderTickets(data && Array.isArray(data.tickets) ? data.tickets : []);
    } catch (error) {
      if (sessionVersion !== state.sessionVersion) {
        return;
      }
      if (error && error.status === 401) {
        return;
      }
      showTicketsError(safeErrorMessage(error));
    }
  }

  function handleBackToChat() {
    showChatPanel();
    els.messageInput.focus();
  }

  function init() {
    els.loginForm.addEventListener("submit", handleLogin);
    els.messageForm.addEventListener("submit", handleMessageSubmit);
    els.talkButton.addEventListener("click", handleTalkToPerson);
    els.newChatButton.addEventListener("click", handleNewChat);
    els.logoutButton.addEventListener("click", handleLogout);
    els.myTicketsButton.addEventListener("click", loadTickets);
    els.backToChatButton.addEventListener("click", handleBackToChat);
    window.addEventListener("pageshow", (event) => {
      if (event.persisted) {
        resetClientState();
        showLoginView();
        hideLoginError();
      }
    });
    resetClientState();
    showLoginView();
  }

  init();
})();
