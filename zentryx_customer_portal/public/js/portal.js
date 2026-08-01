class ZentryxPortal {
  constructor() {
    this.root = document.querySelector(".zcp-shell");
    if (!this.root) return;
    this.chart = null;
    this.context = null;
    this.bindNavigation();
    this.bindTheme();
    this.bindSearch();
    this.bindTicketForm();
    this.bindAdministration();
    this.load();
    this.connectRealtime();
  }

  async call(method, args = {}) {
    const response = await frappe.call({ method: `zentryx_customer_portal.api.${method}`, args });
    return response.message;
  }

  bindNavigation() {
    document.querySelectorAll(".zcp-nav button").forEach((button) => {
      button.addEventListener("click", () => this.showPanel(button.dataset.view));
    });
  }

  bindTheme() {
    const saved = localStorage.getItem("zcp-theme");
    if (saved) document.documentElement.dataset.theme = saved;
    document.getElementById("zcp-theme")?.addEventListener("click", () => {
      const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      localStorage.setItem("zcp-theme", next);
    });
  }

  bindSearch() {
    const input = document.getElementById("zcp-search");
    let timeout;
    input?.addEventListener("input", () => {
      clearTimeout(timeout);
      timeout = setTimeout(async () => {
        if (input.value.trim().length < 2) return;
        const results = await this.call("global_search", { q: input.value.trim() });
        this.toast(`${results.length} result(s) found`);
      }, 350);
    });
  }

  bindTicketForm() {
    document.getElementById("zcp-ticket-customer")?.addEventListener("change", async () => {
      await this.loadEntitlements();
      await this.loadPreviousTickets();
    });
    document.getElementById("zcp-service-entitlement")?.addEventListener("change", () => this.applyEntitlement());
    document.getElementById("zcp-service-department")?.addEventListener("change", () => {
      this.loadPreviousTickets();
      this.loadSimilarTickets();
    });
    document.querySelector("#zcp-ticket-form [name='subject']")?.addEventListener("input", () => {
      clearTimeout(this.similarTimer);
      this.similarTimer = setTimeout(() => this.loadSimilarTickets(), 400);
    });
    document.getElementById("zcp-ticket-form")?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      const payload = Object.fromEntries(form.entries());
      Object.keys(payload).forEach((key) => {
        if (payload[key] === "") delete payload[key];
      });
      await this.call("create_ticket", payload);
      event.currentTarget.reset();
      this.toast("Ticket created");
      await this.loadTickets();
      this.showPanel("tickets");
    });
  }

  async load() {
    this.context = await this.call("portal_context");
    this.applyNavigation();
    const summary = await this.call("dashboard_summary");
    this.renderSummary(summary);
    this.renderActivities(summary.recent_activities || []);
    this.renderChart(summary);
    document.getElementById("zcp-customer-name").textContent = summary.customer_name || "Customer Portal";
    await Promise.all([
      this.safeLoad("tickets", () => this.loadTickets()),
      this.safeLoad("quotations", () => this.loadQuotations()),
      this.safeLoad("invoices", () => this.loadInvoices()),
      this.safeLoad("orders", () => this.loadOrders()),
      this.safeLoad("payments", () => this.loadPayments()),
      this.safeLoad("projects", () => this.loadProjects()),
      this.safeLoad("amc", () => this.loadAmc()),
      this.safeLoad("network", () => this.loadNetwork()),
      this.safeLoad("reports", () => this.loadReports()),
      this.safeLoad("documents", () => this.loadDocuments()),
      this.safeLoad("dashboard", () => this.loadNotifications()),
      this.safeLoad("admin", () => this.loadAdministration()),
      this.safeLoad("support", () => this.loadTicketControls()),
    ]);
  }

  applyNavigation() {
    const allowed = new Set(this.context?.navigation || []);
    document.querySelectorAll(".zcp-nav button").forEach((button) => {
      button.hidden = !allowed.has(button.dataset.view);
    });
  }

  async safeLoad(view, loader) {
    if (this.context?.navigation && !this.context.navigation.includes(view)) return;
    try {
      await loader();
    } catch {
      // Authorization is enforced server-side; failed optional modules should not break portal startup.
    }
  }

  renderSummary(summary) {
    const cards = [
      ["Outstanding Amount", this.currency(summary.outstanding_amount)],
      ["Open Tickets", summary.open_tickets],
      ["Closed Tickets", summary.closed_tickets],
      ["Pending Quotations", summary.pending_quotations],
      ["Active Projects", summary.active_projects],
      ["AMC Expiry", summary.amc_expiry || "-"],
      ["SLA Status", "Tracked"],
      ["Documents", "Available"],
    ];
    document.getElementById("zcp-summary").innerHTML = cards
      .map(([label, value]) => `<article class="zcp-card"><span>${this.escape(label)}</span><strong>${this.escape(value)}</strong></article>`)
      .join("");
  }

  renderActivities(rows) {
    document.getElementById("zcp-activities").innerHTML = rows.length
      ? rows.map((row) => this.row(row.title || row.name, row.doctype, row.modified)).join("")
      : `<div class="zcp-empty">No recent activity.</div>`;
  }

  renderChart(summary) {
    if (!window.Chart) return setTimeout(() => this.renderChart(summary), 100);
    const canvas = document.getElementById("zcp-chart");
    if (!canvas) return;
    this.chart?.destroy();
    this.chart = new Chart(canvas, {
      type: "doughnut",
      data: {
        labels: ["Open Tickets", "Closed Tickets", "Pending Quotations", "Active Projects"],
        datasets: [{
          data: [summary.open_tickets, summary.closed_tickets, summary.pending_quotations, summary.active_projects],
          backgroundColor: ["#0f766e", "#2563eb", "#b45309", "#7c3aed"],
        }],
      },
      options: { plugins: { legend: { position: "bottom" } } },
    });
  }

  async loadTickets() {
    const rows = await this.call("tickets");
    document.getElementById("zcp-tickets").innerHTML = rows.map((row) => this.row(row.subject || row.name, row.status, `${this.escape(row.priority)} · <button class="zcp-link" data-ticket="${this.escape(row.name)}">View</button>`)).join("");
    document.querySelectorAll("[data-ticket]").forEach((button) => button.addEventListener("click", () => this.showTicketDetail(button.dataset.ticket)));
  }

  async showTicketDetail(ticket) {
    const target = document.getElementById("zcp-ticket-detail");
    const data = await this.call("ticket_detail", { ticket });
    const timeline = (data.comments || []).map((item) => this.row(item.owner, item.creation, this.escape(item.content))).join("");
    const files = (data.attachments || []).map((item) => `<a href="${this.escape(item.file_url)}">${this.escape(item.file_name)}</a>`).join(" · ");
    target.innerHTML = `<div class="zcp-panel-head"><h2>${this.escape(data.ticket.subject)}</h2><span>${this.escape(data.ticket.status)}</span></div><p>${this.escape(data.ticket.description || "")}</p><div class="zcp-list">${timeline || "No public replies yet."}</div><div>${files}</div><form id="zcp-attachment-form" class="zcp-form"><input name="attachment" type="file" required><button class="zcp-primary" type="submit">Upload attachment</button></form><form id="zcp-reply-form" class="zcp-form"><textarea name="message" rows="3" required placeholder="Write a reply"></textarea><button class="zcp-primary" type="submit">Reply</button></form>`;
    target.classList.remove("d-none");
    target.querySelector("#zcp-reply-form")?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const message = new FormData(event.currentTarget).get("message");
      await this.call("reply_ticket", { ticket, message });
      this.toast("Reply added");
      await this.showTicketDetail(ticket);
    });
    target.querySelector("#zcp-attachment-form")?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const file = new FormData(event.currentTarget).get("attachment");
      const content = await this.readFile(file);
      await this.call("upload_ticket_attachment", { ticket, file_name: file.name, content });
      this.toast("Attachment uploaded");
      await this.showTicketDetail(ticket);
    });
  }

  async loadQuotations() {
    const rows = await this.call("quotations");
    document.getElementById("zcp-quotations").innerHTML = rows
      .map((row) => this.row(row.name, row.status, `${this.currency(row.grand_total)} · <a href="/api/method/zentryx_customer_portal.api.download_pdf?doctype=Quotation&name=${encodeURIComponent(row.name)}">PDF</a> · <button class="zcp-link" data-quotation="${this.escape(row.name)}" data-action="accept">Accept</button> · <button class="zcp-link" data-quotation="${this.escape(row.name)}" data-action="decline">Decline</button> · <button class="zcp-link" data-quotation="${this.escape(row.name)}" data-action="request_revision">Request revision</button>`))
      .join("");
    document.querySelectorAll("[data-quotation]").forEach((button) => button.addEventListener("click", async () => {
      const comment = button.dataset.action === "request_revision" ? window.prompt("Describe the requested changes") : null;
      if (button.dataset.action === "request_revision" && !comment) return;
      const result = await this.call("quotation_action", { quotation: button.dataset.quotation, action: button.dataset.action, comment });
      this.toast(`Response recorded: ${result.status}`);
    }));
  }

  async loadInvoices() {
    const rows = await this.call("invoices");
    document.getElementById("zcp-invoices").innerHTML = rows
      .map((row) => this.row(row.name, row.status, `${this.currency(row.outstanding_amount)} outstanding · <a href="/api/method/zentryx_customer_portal.api.download_pdf?doctype=Sales%20Invoice&name=${encodeURIComponent(row.name)}">PDF</a>${Number(row.outstanding_amount) > 0 ? ` · <button class="zcp-link" data-pay-invoice="${this.escape(row.name)}">Pay</button>` : ""}`))
      .join("");
    document.querySelectorAll("[data-pay-invoice]").forEach((button) => button.addEventListener("click", async () => {
      const result = await this.call("request_invoice_payment", { invoice: button.dataset.payInvoice });
      if (result.payment_url) window.location.href = result.payment_url;
      else this.toast(`Payment Request ${result.name} is ready`);
    }));
  }

  async loadOrders() {
    const rows = await this.call("sales_orders");
    document.getElementById("zcp-orders").innerHTML = rows.map((row) => this.row(row.name, row.status, `${this.currency(row.grand_total)} · <a href="/api/method/zentryx_customer_portal.api.download_pdf?doctype=Sales%20Order&name=${encodeURIComponent(row.name)}">PDF</a>`)).join("");
  }

  async loadPayments() {
    const [requests, payments] = await Promise.all([this.call("payment_requests"), this.call("payments")]);
    document.getElementById("zcp-payment-requests").innerHTML = requests.map((row) => this.row(row.name, row.status, row.payment_url ? `<a href="${this.escape(row.payment_url)}">Continue payment</a>` : this.currency(row.grand_total))).join("");
    document.getElementById("zcp-payments").innerHTML = payments.map((row) => this.row(row.name, row.status, this.currency(row.paid_amount))).join("");
  }

  async loadReports() {
    const rows = await this.call("sla_reports");
    document.getElementById("zcp-reports").innerHTML = rows.map((row) => this.row(row.report_period, `${row.achieved_uptime || 0}% uptime`, row.report_file ? `<a href="/api/method/zentryx_customer_portal.api.download_sla_report?report=${encodeURIComponent(row.name)}">Download</a>` : "")).join("");
  }

  async loadDocuments() {
    const rows = await this.call("documents");
    document.getElementById("zcp-documents").innerHTML = rows.map((row) => this.row(row.title, row.document_type, `<a href="/api/method/zentryx_customer_portal.api.download_document?document=${encodeURIComponent(row.name)}">Download</a>`)).join("");
  }

  async loadProjects() {
    const rows = await this.call("projects");
    document.getElementById("zcp-projects").innerHTML = rows.map((row) => this.row(row.project_name || row.name, row.status, `${row.percent_complete || 0}%`)).join("");
  }

  async loadAmc() {
    const rows = await this.call("amc");
    document.getElementById("zcp-amc").innerHTML = rows.map((row) => this.row(row.contract_number || row.name, row.status, row.end_date)).join("");
  }

  async loadNetwork() {
    const status = await this.call("network_status");
    const health = status.device_health || [];
    document.getElementById("zcp-network").innerHTML = [
      this.row("Router Status", status.router_status, "REST placeholder"),
      this.row("Firewall Status", status.firewall_status, "REST placeholder"),
      ...health.map((device) => this.row(device.hostname, device.status, [device.vendor, device.model].filter(Boolean).join(" "))),
    ].join("");
  }

  async loadNotifications() {
    const data = await this.call("notifications");
    document.getElementById("zcp-unread").textContent = data.unread_count || 0;
  }

  async loadTicketControls() {
    await Promise.all([this.loadSelectableCustomers(), this.loadServiceDepartments()]);
    await this.loadEntitlements();
  }

  async loadSelectableCustomers() {
    const select = document.getElementById("zcp-ticket-customer");
    if (!select) return;
    try {
      const rows = await this.call("selectable_customers");
      select.innerHTML = `<option value="">Select customer</option>` + rows
        .map((row) => `<option value="${this.escape(row.name)}">${this.escape(row.customer_name)} (${this.escape(row.erpnext_customer)})</option>`)
        .join("");
      select.hidden = rows.length === 0;
    } catch {
      select.hidden = true;
    }
  }

  async loadServiceDepartments() {
    const select = document.getElementById("zcp-service-department");
    if (!select) return;
    const rows = await this.call("service_departments");
    select.innerHTML = `<option value="">Select service department</option>` + rows
      .map((row) => `<option value="${this.escape(row.name)}">${this.escape(row.department_name)}</option>`)
      .join("");
  }

  async loadEntitlements() {
    const select = document.getElementById("zcp-service-entitlement");
    if (!select) return;
    const customer = document.getElementById("zcp-ticket-customer")?.value;
    try {
      const rows = await this.call("service_entitlements", customer ? { customer } : {});
      this.entitlements = rows;
      select.innerHTML = `<option value="">Select covered service</option>` + rows.map((row) => `<option value="${this.escape(row.name)}">${this.escape(row.service_name)}</option>`).join("");
      this.applyEntitlement();
    } catch {
      select.innerHTML = `<option value="">No active covered services</option>`;
    }
  }

  applyEntitlement() {
    const name = document.getElementById("zcp-service-entitlement")?.value;
    const row = (this.entitlements || []).find((item) => item.name === name);
    const department = document.getElementById("zcp-service-department");
    if (department) department.value = row?.service_department || "";
    const target = document.getElementById("zcp-entitlement-details");
    if (target) target.textContent = row ? `Support: ${row.support_hours || "as contracted"} · Response: ${this.duration(row.response_target)} · Resolution: ${this.duration(row.resolution_target)} · Valid until ${row.valid_until}` : "Select a covered service to see support hours and SLA targets.";
    this.loadPreviousTickets();
    this.loadSimilarTickets();
  }

  async loadPreviousTickets() {
    const target = document.getElementById("zcp-previous-tickets");
    const customer = document.getElementById("zcp-ticket-customer")?.value;
    if (!target) return;
    try {
      const rows = await this.call("previous_tickets", {
        ...(customer ? { customer } : {}),
        service_department: document.getElementById("zcp-service-department")?.value,
      });
      target.innerHTML = rows.length
        ? rows.map((row) => this.row(row.subject || row.name, row.status, row.service_department || row.priority)).join("")
        : `<div class="zcp-empty">No previous tickets found.</div>`;
    } catch {
      target.innerHTML = "";
    }
  }

  async loadSimilarTickets() {
    const target = document.getElementById("zcp-similar-tickets");
    const customer = document.getElementById("zcp-ticket-customer")?.value;
    const service_department = document.getElementById("zcp-service-department")?.value;
    const subject = document.querySelector("#zcp-ticket-form [name='subject']")?.value;
    if (!target || !service_department || !subject || subject.length < 4) return;
    try {
      const rows = await this.call("similar_tickets", { ...(customer ? { customer } : {}), service_department, subject });
      target.innerHTML = rows.length
        ? rows.map((row) => this.row(row.subject || row.name, `${row.status} · ${Math.round(row.similarity_score * 100)}%`, `<a href="${row.view_url}">View</a>`)).join("")
        : `<div class="zcp-empty">No similar tickets found.</div>`;
    } catch {
      target.innerHTML = "";
    }
  }

  bindAdministration() {
    document.getElementById("zcp-sync")?.addEventListener("click", async () => {
      await this.call("sync_customers");
      this.toast("Customer synchronization completed");
      await this.loadAdministration();
    });
    document.getElementById("zcp-staff-form")?.addEventListener("submit", async (event) => {
      event.preventDefault();
      await this.call("invite_staff", Object.fromEntries(new FormData(event.currentTarget).entries()));
      event.currentTarget.reset();
      this.toast("Staff invitation created");
      await this.loadStaff();
    });
    document.getElementById("zcp-department-form")?.addEventListener("submit", async (event) => {
      event.preventDefault();
      await this.call("save_department", Object.fromEntries(new FormData(event.currentTarget).entries()));
      event.currentTarget.reset();
      this.toast("Department saved");
      await this.loadDepartments();
    });
  }

  async loadAdministration() {
    await Promise.all([this.loadCustomers(), this.loadStaff(), this.loadDepartments(), this.loadPermissionGroups()]);
  }

  async loadCustomers() {
    const target = document.getElementById("zcp-customers");
    if (!target) return;
    try {
      const rows = await this.call("portal_customers");
      target.innerHTML = rows.map((row) => this.row(row.customer_name, row.status, row.erpnext_customer)).join("");
    } catch {
      target.innerHTML = `<div class="zcp-empty">Customer administration is not available for this account.</div>`;
    }
  }

  async loadStaff() {
    const target = document.getElementById("zcp-staff");
    if (!target) return;
    try {
      const rows = await this.call("portal_staff");
      target.innerHTML = rows.map((row) => this.row(row.full_name || row.email, row.user_type, `${this.escape(row.permission_group || "")} · <button class="zcp-link" data-staff-toggle="${this.escape(row.name)}" data-enabled="${row.enabled ? 0 : 1}">${row.enabled ? "Disable" : "Enable"}</button> · <button class="zcp-link" data-staff-reset="${this.escape(row.name)}">Reset password</button>`)).join("");
      document.querySelectorAll("[data-staff-toggle]").forEach((button) => button.addEventListener("click", async () => {
        await this.call("set_staff_enabled", { portal_user: button.dataset.staffToggle, enabled: button.dataset.enabled });
        await this.loadStaff();
      }));
      document.querySelectorAll("[data-staff-reset]").forEach((button) => button.addEventListener("click", async () => {
        await this.call("reset_staff_password", { portal_user: button.dataset.staffReset });
        this.toast("Password reset email sent");
      }));
    } catch {
      target.innerHTML = `<div class="zcp-empty">Staff management is not available for this account.</div>`;
    }
  }

  async loadDepartments() {
    const target = document.getElementById("zcp-departments");
    if (!target) return;
    const rows = await this.call("portal_departments");
    target.innerHTML = rows.map((row) => this.row(row.department_name, row.enabled ? "Enabled" : "Disabled", "")).join("");
    const select = document.getElementById("zcp-staff-department");
    if (select) select.innerHTML = `<option value="">Department</option>` + rows.filter((row) => row.enabled).map((row) => `<option value="${this.escape(row.name)}">${this.escape(row.department_name)}</option>`).join("");
  }

  async loadPermissionGroups() {
    const rows = await this.call("permission_groups");
    const select = document.getElementById("zcp-staff-permission");
    if (select) select.innerHTML = `<option value="">Permission group</option>` + rows.map((row) => `<option value="${this.escape(row.name)}">${this.escape(row.group_name)}</option>`).join("");
  }

  showPanel(name) {
    document.querySelectorAll(".zcp-nav button").forEach((button) => button.classList.toggle("active", button.dataset.view === name));
    document.querySelectorAll("[data-panel]").forEach((panel) => panel.classList.toggle("d-none", panel.dataset.panel !== name));
  }

  connectRealtime() {
    if (!frappe.realtime) return;
    frappe.realtime.on("zentryx_portal_notification", () => this.loadNotifications());
  }

  row(title, meta, tail) {
    return `<div class="zcp-row"><div><strong>${this.escape(title || "-")}</strong><small>${this.escape(meta || "")}</small></div><span>${tail || ""}</span></div>`;
  }

  currency(value) {
    return Number(value || 0).toLocaleString(undefined, { style: "currency", currency: frappe.boot.sysdefaults?.currency || "INR" });
  }

  duration(seconds) {
    if (!seconds) return "not specified";
    const hours = Number(seconds) / 3600;
    return `${Number.isInteger(hours) ? hours : hours.toFixed(1)}h`;
  }

  readFile(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(file);
    });
  }

  escape(value) {
    const element = document.createElement("span");
    element.textContent = String(value ?? "");
    return element.innerHTML;
  }

  toast(message) {
    if (frappe.show_alert) frappe.show_alert({ message, indicator: "green" });
  }
}

document.addEventListener("DOMContentLoaded", () => new ZentryxPortal());
