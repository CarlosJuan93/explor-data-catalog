import {
  getRayfinClient,
  initializeFabricAuth,
  signInWithFabric,
} from "./services/rayfin-client.js";

(function () {
  "use strict";

  let products = [];
  const grid = document.getElementById("product-grid");
  const searchInput = document.getElementById("search-input");
  const resultsCount = document.getElementById("results-count");
  const emptyState = document.getElementById("empty-state");
  const errorState = document.getElementById("catalog-error");
  const errorMessage = document.getElementById("catalog-error-message");
  const authNotice = document.getElementById("auth-notice");
  const authMessage = document.getElementById("auth-message");
  const signInButton = document.getElementById("sign-in-button");
  const filterGroup = document.getElementById("filter-group");
  const refreshStatus = document.getElementById("refresh-status");
  const sourceStatus = document.getElementById("catalog-source-status");
  const dialog = document.getElementById("detail-dialog");
  const detailPanel = document.getElementById("detail-panel");
  let activeFilter = "all";
  let activeProduct = null;
  let activeTab = "overview";
  let isAuthenticated = false;
  let snapshotPollingStarted = false;

  const personInitials = (name) =>
    String(name || "")
      .trim()
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((part) => part[0].toUpperCase())
      .join("") || "NA";

  const icon = (name) => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "icon");
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", `#icon-${name}`);
    svg.append(use);
    return svg;
  };

  const node = (tag, className, text) => {
    const item = document.createElement(tag);
    if (className) item.className = className;
    if (text !== undefined && text !== null) item.textContent = text;
    return item;
  };

  const countFields = (product) =>
    product.tables.reduce((total, table) => total + table.fields.length, 0);

  const countRestricted = (product) =>
    product.tables.reduce(
      (total, table) =>
        total + table.fields.filter((field) => field.classification === "restricted").length,
      0,
    );

  function setCatalogMetrics() {
    const fields = products.reduce((total, product) => total + countFields(product), 0);
    const restricted = products.reduce((total, product) => total + countRestricted(product), 0);
    document.getElementById("nav-count").textContent = String(products.length).padStart(2, "0");
    document.getElementById("metric-products").textContent = String(products.length).padStart(2, "0");
    document.getElementById("metric-fields").textContent = String(fields).padStart(2, "0");
    document.getElementById("metric-restricted").textContent = String(restricted).padStart(2, "0");
  }

  function renderFilters() {
    const domains = [...new Set(products.map((product) => product.domain).filter(Boolean))].sort(
      (left, right) => left.localeCompare(right),
    );
    const filters = [{ value: "all", label: "All products" }].concat(
      domains.map((domain) => ({ value: domain, label: domain })),
    );

    if (activeFilter !== "all" && !domains.includes(activeFilter)) activeFilter = "all";
    filterGroup.replaceChildren(
      ...filters.map(({ value, label }) => {
        const button = node("button", "filter-button", label);
        button.type = "button";
        button.dataset.filter = value;
        const selected = activeFilter === value;
        button.classList.toggle("is-selected", selected);
        button.setAttribute("aria-pressed", String(selected));
        button.addEventListener("click", () => {
          activeFilter = value;
          renderFilters();
          renderProducts();
        });
        return button;
      }),
    );
  }

  const accentPalette = [
    ["#0a84ff", "#5e5ce6"],
    ["#30d158", "#00b8a9"],
    ["#ff9f0a", "#ff375f"],
    ["#bf5af2", "#5e5ce6"],
    ["#64d2ff", "#0a84ff"],
    ["#ff375f", "#bf5af2"],
  ];

  // Stable color per domain so tiles of one domain always look alike.
  const applyAccent = (element, domain) => {
    let hash = 0;
    for (const char of String(domain || "other")) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
    const [from, to] = accentPalette[hash % accentPalette.length];
    element.style.setProperty("--accent-from", from);
    element.style.setProperty("--accent-to", to);
  };

  function makeProductCard(product) {
    const card = node("article", "product-card");
    card.dataset.productId = product.id;
    applyAccent(card, product.domain);

    const top = node("div", "product-card-top");
    const category = node("span", "category-label");
    category.append(node("span", "category-dot"));
    category.append(document.createTextNode(String(product.domain || "Other").toUpperCase()));
    const active = node("span", "active-label");
    active.append(node("span", "status-dot"));
    active.append(document.createTextNode(` ${String(product.status || "active").toUpperCase()}`));
    const glyph = icon("table");
    glyph.classList.add("cover-glyph");
    top.append(category, active, glyph);

    const body = node("div", "product-card-body");
    const title = node("h3", "product-title", product.name);
    const tableLabel = node("div", "table-identifier");
    tableLabel.append(icon("table"), node("code", "", product.tableName));
    const summary = node("p", "product-summary", product.purpose);

    const cardStats = node("div", "card-stats");
    const entityStat = node("span", "card-stat");
    entityStat.append(icon("table"), document.createTextNode(`${product.tables.length} table`));
    const fieldStat = node("span", "card-stat");
    fieldStat.append(document.createTextNode(`${countFields(product)} fields`));
    cardStats.append(entityStat, fieldStat);
    if (countRestricted(product) > 0) {
      const restrictedStat = node("span", "card-stat card-stat-restricted");
      restrictedStat.append(icon("shield"), document.createTextNode(`${countRestricted(product)} restricted`));
      cardStats.append(restrictedStat);
    }

    const divider = node("div", "card-divider");
    const footer = node("div", "product-card-footer");
    const owner = node("div", "owner-mini");
    owner.append(node("span", "owner-avatar", personInitials(product.owner)));
    const ownerText = node("span", "owner-mini-copy");
    ownerText.append(node("span", "", "OWNED BY"), node("strong", "", product.ownerTeam));
    owner.append(ownerText);
    const openButton = node("button", "open-product-button");
    openButton.type = "button";
    openButton.append(document.createTextNode("Explore"), icon("arrow"));
    openButton.setAttribute("aria-label", `Explore ${product.name}`);
    openButton.addEventListener("click", () => openProduct(product));
    footer.append(owner, openButton);

    body.append(title, tableLabel, summary, cardStats, divider, footer);
    card.append(top, body);
    card.addEventListener("click", (event) => {
      if (!event.target.closest("button")) openProduct(product);
    });
    return card;
  }

  function renderProducts() {
    const query = searchInput.value.trim().toLowerCase();
    const filtered = products.filter((product) => {
      const searchable = [
        product.name,
        product.domain,
        product.tableName,
        product.purpose,
        product.usage,
        product.ownerTeam,
        ...product.tables.flatMap((table) => [
          table.name,
          ...table.fields.map((field) => `${field.name} ${field.description}`),
        ]),
      ]
        .join(" ")
        .toLowerCase();
      const matchesDomain = activeFilter === "all" || product.domain === activeFilter;
      return matchesDomain && (!query || searchable.includes(query));
    });

    grid.replaceChildren(...filtered.map(makeProductCard));
    const countLabel = filtered.length === 1 ? "product" : "products";
    resultsCount.textContent = `${filtered.length} ${countLabel}`;
    document.getElementById("empty-state-title").textContent =
      products.length === 0 ? "No data products published from MAIN yet" : "No products found";
    document.getElementById("empty-state-copy").textContent =
      products.length === 0
        ? "Run a catalog refresh after publishing data product contracts to the main branch."
        : "Try another search or clear the selected filter.";
    emptyState.hidden = filtered.length !== 0;
    grid.hidden = filtered.length === 0;
  }

  function addDefinition(parent, label, value) {
    const item = node("div", "definition-item");
    item.append(node("span", "definition-label", label), node("p", "definition-value", value));
    parent.append(item);
  }

  function renderOverview(product) {
    const wrap = node("div", "overview-content");
    const describedTables = product.tables.filter((table) => table.description);
    if (describedTables.length) {
      const entityDescriptions = node("section", "entity-description-section");
      entityDescriptions.append(node("div", "panel-kicker", "ENTITY DESCRIPTION"));
      describedTables.forEach((table) => {
        const entity = node("div", "entity-description-item");
        entity.append(node("code", "entity-description-name", table.name));
        entity.append(node("p", "entity-description-copy", table.description));
        entityDescriptions.append(entity);
      });
      wrap.append(entityDescriptions);
    }

    const purpose = node("section", "overview-section");
    purpose.append(node("div", "panel-kicker", "ABOUT THIS PRODUCT"));
    purpose.append(node("p", "overview-description", product.purpose));
    const definitions = node("div", "definition-grid");
    addDefinition(definitions, "CONTRACT ID", product.contractId);
    addDefinition(definitions, "BEST USED FOR", product.usage);
    addDefinition(definitions, "LIMITATIONS", product.limitations);
    purpose.append(definitions);

    const infoGrid = node("div", "info-card-grid");
    const ownerCard = node("article", "info-card owner-info-card");
    ownerCard.append(node("span", "info-card-label", "PRODUCT OWNER"));
    const ownerLine = node("div", "owner-detail");
    ownerLine.append(node("span", "owner-avatar owner-avatar-large", personInitials(product.owner)));
    const ownerName = node("div", "");
    ownerName.append(node("strong", "", product.owner), node("span", "", product.ownerTeam));
    ownerLine.append(ownerName);
    ownerCard.append(ownerLine);
    const stewardLine = node("p", "steward-line", `Data steward · ${product.steward}`);
    ownerCard.append(stewardLine);
    if (product.ownerEmail) {
      const email = node("a", "contact-link", product.ownerEmail);
      email.href = `mailto:${product.ownerEmail}`;
      ownerCard.append(email);
    }

    const sourceCard = node("article", "info-card");
    sourceCard.append(node("span", "info-card-label", "DATA LOCATION"));
    sourceCard.append(node("strong", "source-platform", product.platform));
    sourceCard.append(node("code", "source-location", product.location));
    sourceCard.append(node("span", "source-server", product.server));

    infoGrid.append(ownerCard, sourceCard);
    wrap.append(purpose, infoGrid);

    if (product.slas.length) {
      const sla = node("section", "sla-section");
      const slaHeader = node("div", "sla-heading");
      slaHeader.append(icon("clock"), node("h3", "", "Service levels"));
      sla.append(slaHeader);
      const slaGrid = node("div", "sla-grid");
      product.slas.forEach((item) => {
        const slaCard = node("div", "sla-card");
        slaCard.append(node("span", "sla-label", item.label), node("strong", "", item.value));
        slaCard.append(node("span", "sla-field", `Measured on ${item.field}`));
        slaGrid.append(slaCard);
      });
      sla.append(slaGrid);
      wrap.append(sla);
    }
    return wrap;
  }

  function renderSchema(product) {
    const wrap = node("div", "schema-content");
    const intro = node("div", "schema-intro");
    intro.append(
      node("p", "", "Explore the fields, types, and sensitivity classifications defined by this contract."),
      node("span", "schema-total", `${countFields(product)} fields`),
    );
    wrap.append(intro);

    product.tables.forEach((table) => {
      const tableDetails = node("details", "schema-table");
      tableDetails.open = true;
      const summary = node("summary", "schema-table-summary");
      const tableIcon = node("span", "table-icon-badge");
      tableIcon.append(icon("table"));
      const tableName = node("span", "table-name-copy");
      tableName.append(node("strong", "", table.name), node("span", "", table.granularity));
      summary.append(tableIcon, tableName, node("span", "field-count", `${table.fields.length} fields`), icon("chevron"));
      tableDetails.append(summary);
      tableDetails.append(node("p", "table-description", table.description));

      const tableWrap = node("div", "field-table-wrap");
      const fieldTable = node("table", "field-table");
      const thead = node("thead");
      const headerRow = node("tr");
      ["FIELD", "TYPE", "CLASSIFICATION", "DETAILS"].forEach((label) => headerRow.append(node("th", "", label)));
      thead.append(headerRow);
      const tbody = node("tbody");

      table.fields.forEach((field) => {
        const row = node("tr");
        const nameCell = node("td", "field-name-cell");
        const fieldName = node("code", "", field.name);
        nameCell.append(fieldName);
        if (field.primaryKey) nameCell.append(node("span", "key-badge", "PK"));

        const typeCell = node("td", "field-type-cell");
        typeCell.append(node("code", "", field.logicalType));
        typeCell.append(node("span", "physical-type", field.physicalType));

        const classificationCell = node("td");
        classificationCell.append(node("span", `classification-pill classification-${field.classification}`, field.classification));

        const detailsCell = node("td", "field-details-cell");
        const fieldDetails = node("details", "field-details");
        const fieldSummary = node("summary", "field-details-summary");
        fieldSummary.append(document.createTextNode(field.required ? "Required" : "Optional"), icon("chevron"));
        fieldDetails.append(fieldSummary);
        const fieldDescription = node("p", "field-description", field.description);
        fieldDetails.append(fieldDescription);
        fieldDetails.append(
          node("span", "field-extra", `Physical column: ${field.physicalName || field.name.toUpperCase()}`),
        );
        if (field.relationship) {
          fieldDetails.append(node("span", "field-extra", `References ${field.relationship}`));
        }
        if (field.values?.length) {
          fieldDetails.append(node("span", "field-extra", `Allowed values: ${field.values.join(", ")}`));
        }
        if (field.examples?.length) {
          fieldDetails.append(node("span", "field-extra", `Examples: ${field.examples.join(", ")}`));
        }
        detailsCell.append(fieldDetails);
        row.append(nameCell, typeCell, classificationCell, detailsCell);
        tbody.append(row);
      });

      fieldTable.append(thead, tbody);
      tableWrap.append(fieldTable);
      tableDetails.append(tableWrap);
      wrap.append(tableDetails);
    });
    return wrap;
  }

  function renderAccess(product) {
    const wrap = node("div", "access-content");
    const intro = node("div", "access-intro");
    intro.append(
      node("p", "", "Access is role-based and requires the approvals listed below."),
      node("span", "restricted-summary", `${countRestricted(product)} restricted fields`),
    );
    wrap.append(intro);

    const roleHeading = node("div", "subsection-heading");
    roleHeading.append(node("h3", "", "Access roles"), node("span", "", `${product.roles.length} roles`));
    wrap.append(roleHeading);

    const roleList = node("div", "role-list");
    product.roles.forEach((role) => {
      const roleCard = node("details", "role-card");
      const summary = node("summary", "role-summary");
      const roleIcon = node("span", `role-access-icon role-${role.access}`);
      roleIcon.append(icon(role.access === "read" ? "grid" : "shield"));
      const roleName = node("span", "role-name-copy");
      roleName.append(node("strong", "", role.name), node("span", "", `${role.access.toUpperCase()} ACCESS`));
      summary.append(roleIcon, roleName, node("span", "role-access-pill", role.access), icon("chevron"));
      const content = node("div", "role-details");
      content.append(node("p", "", role.description));
      const approvers = node("div", "approver-line");
      approvers.append(node("span", "", "APPROVAL PATH"), node("strong", "", role.approvers));
      content.append(approvers);
      roleCard.append(summary, content);
      roleList.append(roleCard);
    });
    wrap.append(roleList);

    const team = node("section", "governance-team");
    team.append(node("div", "panel-kicker", "OWNERSHIP"));
    const teamGrid = node("div", "team-grid");
    [
      { label: "Data product owner", name: product.owner, team: product.ownerTeam, initials: "AM" },
      { label: "Data steward", name: product.steward, team: "Business definitions & quality", initials: "ST" },
    ].forEach((member) => {
      const person = node("div", "team-person");
      person.append(node("span", "owner-avatar", member.initials));
      const copy = node("span", "team-person-copy");
      copy.append(node("span", "", member.label), node("strong", "", member.name), node("small", "", member.team));
      person.append(copy);
      teamGrid.append(person);
    });
    team.append(teamGrid);
    wrap.append(team);

    const notice = node("aside", "governance-notice");
    notice.append(icon("shield"));
    notice.append(
      node(
        "p",
        "",
        "This catalog documents access intent and approval paths. Actual permissions must be configured and enforced in the data platform.",
      ),
    );
    wrap.append(notice);
    return wrap;
  }

  function renderDetailTab() {
    if (!activeProduct) return;
    detailPanel.replaceChildren();
    if (activeTab === "overview") detailPanel.append(renderOverview(activeProduct));
    if (activeTab === "schema") detailPanel.append(renderSchema(activeProduct));
    if (activeTab === "access") detailPanel.append(renderAccess(activeProduct));
  }

  function openProduct(product) {
    activeProduct = product;
    activeTab = "overview";
    const detailIcon = document.getElementById("detail-icon");
    detailIcon.className = "detail-product-icon";
    applyAccent(detailIcon, product.domain);
    document.getElementById("detail-title").textContent = product.name;
    document.getElementById("detail-version").textContent =
      `ODCS v${product.odcsVersion} · Contract v${product.version}`;
    document.getElementById("dialog-domain").textContent = product.domain.toUpperCase();
    document.getElementById("schema-tab-count").textContent = countFields(product);
    const statusPill = document.querySelector(".status-pill");
    statusPill.replaceChildren(
      node("span", "status-dot"),
      document.createTextNode(` ${String(product.status || "active").toUpperCase()}`),
    );
    document.querySelectorAll(".detail-tab").forEach((tab) => {
      const selected = tab.dataset.tab === activeTab;
      tab.classList.toggle("is-active", selected);
      tab.setAttribute("aria-selected", String(selected));
    });
    renderDetailTab();
    if (!dialog.open) dialog.showModal();
  }

  document.querySelectorAll(".detail-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      activeTab = tab.dataset.tab;
      document.querySelectorAll(".detail-tab").forEach((item) => {
        const selected = item === tab;
        item.classList.toggle("is-active", selected);
        item.setAttribute("aria-selected", String(selected));
      });
      renderDetailTab();
    });
  });

  searchInput.addEventListener("input", renderProducts);
  document.getElementById("clear-search").addEventListener("click", () => {
    searchInput.value = "";
    activeFilter = "all";
    renderFilters();
    renderProducts();
    searchInput.focus();
  });

  document.getElementById("dialog-close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "/" && !dialog.open && document.activeElement !== searchInput) {
      event.preventDefault();
      searchInput.focus();
    }
  });

  function setCatalogError(message) {
    errorMessage.textContent = message;
    errorState.hidden = false;
    if (products.length === 0) grid.hidden = true;
  }

  function clearCatalogError() {
    errorState.hidden = true;
    errorMessage.textContent = "";
  }

  function showSnapshot(snapshot) {
    if (!snapshot || !Array.isArray(snapshot.products) || !snapshot.source) {
      throw new Error("The catalog snapshot has an invalid format.");
    }
    products = snapshot.products;
    sourceStatus.replaceChildren(
      node("span", "status-dot"),
      document.createTextNode(
        ` ${String(snapshot.source.branch || "main").toUpperCase()} · ${String(snapshot.source.revision || "").slice(0, 7)}`,
      ),
    );
    document.getElementById("sidebar-source-status").textContent =
      `Connected to ${String(snapshot.source.branch || "main").toUpperCase()}`;
    refreshStatus.textContent = snapshot.generatedAt
      ? `Last refreshed ${new Date(snapshot.generatedAt).toLocaleString()}`
      : "Catalog snapshot loaded";
    renderFilters();
    setCatalogMetrics();
    renderProducts();
    if (activeProduct) {
      const updatedProduct = products.find((product) => product.id === activeProduct.id);
      if (updatedProduct) {
        activeProduct = updatedProduct;
        renderDetailTab();
      }
    }
  }

  // The report table exists once the refresh notebook has run; the catalog works without it.
  async function loadImportIssues(rayfin) {
    const notice = document.getElementById("import-notice");
    try {
      const rows = await rayfin.connectors.catalog.CatalogImportIssue.select([
        "path",
        "status",
        "message",
      ]).execute();
      const issues = rows.filter((row) => row.status === "warning" || row.status === "error");
      const errors = issues.filter((row) => row.status === "error").length;
      if (issues.length === 0) {
        notice.hidden = true;
        return;
      }
      notice.classList.toggle("has-errors", errors > 0);
      document.getElementById("import-notice-summary").textContent =
        errors > 0
          ? `${errors} data contract${errors === 1 ? "" : "s"} could not be published`
          : `${issues.length} data contract${issues.length === 1 ? "" : "s"} published with warnings`;
      document.getElementById("import-notice-list").replaceChildren(
        ...issues.map((row) => {
          const item = node("li", `import-issue import-issue-${row.status}`);
          item.append(node("code", "", row.path), node("span", "", row.message));
          return item;
        }),
      );
      notice.hidden = false;
    } catch {
      notice.hidden = true;
    }
  }

  async function loadSnapshot() {
    const rayfin = await getRayfinClient();
    const rows = await rayfin.connectors.catalog.CatalogProduct.select([
      "id",
      "name",
      "productJson",
      "sourceProvider",
      "repository",
      "branch",
      "revision",
      "generatedAt",
    ]).execute();
    if (rows.length === 0) throw new Error("The catalog table contains no data products yet.");

    const first = rows[0];
    const products = rows
      .map((row) => JSON.parse(row.productJson))
      .sort((a, b) => String(a.name).localeCompare(String(b.name)));
    showSnapshot({
      source: {
        provider: first.sourceProvider,
        repository: first.repository,
        branch: first.branch,
        revision: first.revision,
      },
      generatedAt: first.generatedAt,
      products,
    });
    clearCatalogError();
    loadImportIssues(rayfin);
  }

  function startSnapshotPolling() {
    if (snapshotPollingStarted) return;
    snapshotPollingStarted = true;
    window.setInterval(() => {
      if (isAuthenticated) {
        loadSnapshot().catch((error) => {
          refreshStatus.textContent = "Could not check for a newer snapshot";
          setCatalogError(error instanceof Error ? error.message : "Catalog load failed.");
        });
      }
    }, 5 * 60 * 1000);
  }

  signInButton.addEventListener("click", async () => {
    signInButton.disabled = true;
    authMessage.textContent = "Signing in with Fabric…";
    try {
      await signInWithFabric();
      isAuthenticated = true;
      authNotice.hidden = true;
      startSnapshotPolling();
      await loadSnapshot();
    } catch (error) {
      const message = error instanceof Error ? error.message : "Fabric sign-in failed.";
      if (isAuthenticated) {
        setCatalogError(message);
      } else {
        authMessage.textContent = message;
        authNotice.hidden = false;
      }
    } finally {
      signInButton.disabled = false;
    }
  });

  async function bootstrapCatalog() {
    try {
      const session = await initializeFabricAuth();
      isAuthenticated = Boolean(session);
      if (!isAuthenticated) {
        authNotice.hidden = false;
        return;
      }
      authNotice.hidden = true;
      startSnapshotPolling();
      await loadSnapshot();
    } catch (error) {
      setCatalogError(error instanceof Error ? error.message : "Catalog initialization failed.");
    }
  }

  renderFilters();
  renderProducts();
  bootstrapCatalog();
})();
