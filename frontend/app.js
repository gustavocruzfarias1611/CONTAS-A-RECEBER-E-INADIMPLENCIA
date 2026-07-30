"use strict";

const CONFIG = {
  pageSize: 10,
  currency: new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 0 }),
  currencyFull: new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }),
  number: new Intl.NumberFormat("pt-BR"),
  date: new Intl.DateTimeFormat("pt-BR"),
  month: new Intl.DateTimeFormat("pt-BR", { month: "short" })
};

const state = {
  clients: [],
  installments: [],
  filteredClients: [],
  filteredInstallments: [],
  currentTab: "overview",
  pages: { clients: 1, delinquency: 1, installments: 1 },
  sorting: {},
  alertGroup: "preventive",
  reviewedAlerts: new Set(JSON.parse(localStorage.getItem("siengeReviewedAlerts") || "[]")),
  meta: {},
  dataMode: "loading"
};

const AGING_ORDER = ["A vencer em até 15 dias", "1 a 15 dias", "16 a 30 dias", "31 a 60 dias", "61 a 90 dias", "91 a 180 dias", "Acima de 180 dias"];
const TODAY = startOfDay(new Date());

function startOfDay(date) { const d = new Date(date); d.setHours(0,0,0,0); return d; }
function addDays(date, days) { const d = new Date(date); d.setDate(d.getDate() + days); return d; }
function addMonths(date, months) { const d = new Date(date); d.setMonth(d.getMonth() + months); return d; }
function daysBetween(a, b) { return Math.floor((startOfDay(a) - startOfDay(b)) / 86400000); }
function clamp(n, min, max) { return Math.min(Math.max(n, min), max); }
function safeNumber(v) { if (typeof v === "number") return v; if (!v) return 0; return Number(String(v).replace(/R\$|\s/g, "").replace(/\./g, "").replace(",", ".")) || 0; }
function normalizeText(v) { return String(v ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim(); }
function formatDate(value) { if (!value) return "—"; const d = new Date(value); return Number.isNaN(d.getTime()) ? "—" : CONFIG.date.format(d); }
function formatCurrency(v, full = false) { return (full ? CONFIG.currencyFull : CONFIG.currency).format(Number(v) || 0); }
function percent(v) { return `${(Number(v) || 0).toFixed(1).replace(".", ",")}%`; }
function idFrom(parts) { return parts.map(p => normalizeText(p).replace(/\W/g, "")).join("-"); }
function escapeHtml(v) { return String(v ?? "").replace(/[&<>'"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;",'"':"&quot;"}[c])); }

function getAging(dueDate, balance) {
  if (balance <= 0) return "Liquidada";
  const delta = daysBetween(TODAY, new Date(dueDate));
  if (delta < 0 && delta >= -15) return "A vencer em até 15 dias";
  if (delta < -15) return "A vencer";
  if (delta <= 15) return "1 a 15 dias";
  if (delta <= 30) return "16 a 30 dias";
  if (delta <= 60) return "31 a 60 dias";
  if (delta <= 90) return "61 a 90 dias";
  if (delta <= 180) return "91 a 180 dias";
  return "Acima de 180 dias";
}

function buildClientFromInstallments(base) {
  const list = base.installments;
  const paidValue = list.reduce((s, x) => s + x.receivedValue, 0);
  const overdue = list.filter(x => x.balance > 0 && x.dueDate && new Date(x.dueDate) < TODAY);
  const toDue = list.filter(x => x.balance > 0 && x.dueDate && new Date(x.dueDate) >= TODAY);
  const overdueValue = overdue.reduce((s,x) => s + x.balance, 0);
  const toDueValue = toDue.reduce((s,x) => s + x.balance, 0);
  const lastPaid = list.filter(x => x.receivedValue > 0).sort((a,b) => new Date(b.dueDate)-new Date(a.dueDate))[0];
  const nextDue = [...toDue].sort((a,b) => new Date(a.dueDate)-new Date(b.dueDate))[0];
  const oldest = [...overdue].sort((a,b) => new Date(a.dueDate)-new Date(b.dueDate))[0];
  const latest = [...overdue].sort((a,b) => new Date(b.dueDate)-new Date(a.dueDate))[0];
  const avgLate = overdue.length ? overdue.reduce((s,x)=>s+x.daysLate,0)/overdue.length : 0;
  const maxLate = overdue.length ? Math.max(...overdue.map(x=>x.daysLate)) : 0;
  const status = overdue.length ? "Inadimplente" : toDue.length ? "A vencer" : "Adimplente";
  const risk = calculateRisk(overdueValue, maxLate, overdue.length, base.contractValue);

  const validDates = value => value && value !== "—" && !Number.isNaN(new Date(value).getTime());
  const lastAction = list
    .map(x => x.lastAction)
    .filter(validDates)
    .sort((a,b) => new Date(b)-new Date(a))[0] || null;
  const nextAction = list
    .map(x => x.nextAction)
    .filter(validDates)
    .sort((a,b) => new Date(a)-new Date(b))[0] || null;

  const collectionStatuses = [...new Set(
    overdue.map(x => x.collectionStatus).filter(v => v && v !== "Preventivo")
  )];
  const actualNotes = [...new Set(list.map(x => x.notes).filter(Boolean))];

  return {
    ...base,
    paidValue,
    balance: list.reduce((s, x) => s + x.balance, 0),
    overdueValue,
    toDueValue,
    paidInstallments: list.filter(x=>x.status==="Paga").length,
    openInstallments: list.filter(x=>x.balance>0).length,
    overdueInstallments: overdue.length,
    lastPaidDate: lastPaid?.dueDate || null,
    nextDueDate: nextDue?.dueDate || null,
    financialStatus: status,
    contractStatus: list.some(x=>x.balance>0) ? "Ativo" : "Quitado",
    paidPercent: base.contractValue ? Math.min(100, paidValue/base.contractValue*100) : 0,
    delinquencyPercent: base.contractValue ? overdueValue/base.contractValue*100 : 0,
    firstOpenDueDate: oldest?.dueDate || null,
    oldestDueDate: oldest?.dueDate || null,
    latestOverdueDate: latest?.dueDate || null,
    maxDaysLate: maxLate,
    avgDaysLate: avgLate,
    lastContact: lastAction ? formatDate(lastAction) : "—",
    nextAction: nextAction ? formatDate(nextAction) : "—",
    negotiationStatus: overdue.length
      ? (collectionStatuses.join(", ") || "Sem contato registrado")
      : "Sem pendência",
    notes: actualNotes.join(" | "),
    riskScore: risk.score,
    riskLevel: risk.level
  };
}

function calculateRisk(value, days, qty, contractValue) {
  const exposure = contractValue ? value / contractValue : 0;
  const score = clamp(Math.round((Math.min(days,240)/240)*45 + Math.min(exposure,.35)/.35*35 + Math.min(qty,8)/8*20),0,100);
  const level = score >= 75 ? "Crítico" : score >= 50 ? "Alto" : score >= 25 ? "Moderado" : "Baixo";
  return { score, level };
}

function setConnectionState(type, title, message) {
  const banner = document.getElementById("connectionBanner");
  banner.className = `connection-banner ${type}`;
  banner.innerHTML = `<strong>${escapeHtml(title)}</strong><span>${escapeHtml(message)}</span>`;
}

function apiErrorMessage(payload, fallback) {
  if (payload && typeof payload.detail === "string") return payload.detail;
  return fallback || "Não foi possível carregar os dados do banco.";
}

async function loadData(force = false) {
  state.dataMode = "loading";
  setConnectionState("loading", "Conectando ao backup do Sienge...", "Localizando automaticamente clientes, contratos, títulos e parcelas.");
  document.getElementById("baseStatus").textContent = "Conectando ao Sienge";
  document.getElementById("lastUpdate").textContent = "Aguardando banco de dados";
  try {
    const response = await fetch(`/api/dashboard/data${force ? "?refresh=true" : ""}`, { headers: { "Accept": "application/json" }, cache: "no-store" });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(apiErrorMessage(payload, `Erro HTTP ${response.status}`));
    if (!Array.isArray(payload.installments)) throw new Error("A API não retornou a lista de parcelas esperada.");
    state.installments = payload.installments;
    state.clients = mergeClientCatalog(rebuildClients(state.installments), payload.clientCatalog || []);
    state.meta = payload;
    state.dataMode = "database";
    const source = payload.source || "fonte identificada";
    const confidence = payload.discovery?.confidence;
    const registered = payload.registeredClientCount;
    const detail = `${CONFIG.number.format(payload.recordsReturned || 0)} parcelas carregadas${registered != null ? ` • ${CONFIG.number.format(registered)} clientes cadastrados` : ""}${confidence != null ? ` • mapeamento ${confidence}%` : ""}`;
    setConnectionState(payload.truncated ? "warning" : "success", `Dados reais carregados de ${source}`, payload.truncated ? `${detail} • limite de registros atingido` : detail);
    document.getElementById("baseStatus").textContent = "Banco Sienge conectado";
    document.getElementById("lastUpdate").textContent = `Atualizado em ${new Date(payload.generatedAt || Date.now()).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" })}`;
    return true;
  } catch (error) {
    console.error(error);
    state.clients = [];
    state.installments = [];
    state.filteredClients = [];
    state.filteredInstallments = [];
    state.meta = { error: error.message };
    state.dataMode = "error";
    localStorage.removeItem("siengeDashboardData");
    setConnectionState(
      "error",
      "Nenhum dado exibido — leitura do PostgreSQL não concluída",
      `${error.message} O dashboard foi bloqueado para não mostrar dados fictícios ou importados.`
    );
    document.getElementById("baseStatus").textContent = "Banco Sienge não carregado";
    document.getElementById("lastUpdate").textContent = "Sem dados locais ou demonstrativos";
    return false;
  }
}

async function refreshDatabase() {
  const button = document.getElementById("refreshDatabase");
  button.disabled = true;
  button.textContent = "Atualizando...";
  try {
    await loadData(true);
    populateFilters();
    resetFilters(false);
    renderAll();
    toast(state.dataMode === "database" ? "Dados do banco atualizados." : "Não foi possível atualizar o banco.");
  } finally {
    button.disabled = false;
    button.textContent = "Atualizar banco";
  }
}

function rebuildClients(installments) {
  const groupKey = x => [x.clientId || x.client, x.contract, x.work, x.unit].join("|");
  const groups = Object.groupBy ? Object.groupBy(installments, groupKey) : installments.reduce((acc,x)=>((acc[groupKey(x)] ||= []).push(x),acc),{});
  return Object.values(groups).map(list => {
    const x = list[0];
    const contractValue = list.reduce((s,i)=>s+i.originalValue,0);
    return buildClientFromInstallments({ id:x.clientId||idFrom([x.client,x.contract]), code:x.clientId||"—", name:x.client, cpfCnpj:x.cpfCnpj,
      phone:x.phone,email:x.email,work:x.work,enterprise:x.enterprise,block:x.block,unit:x.unit,contract:x.contract,saleDate:x.saleDate||list[0].issueDate,
      contractValue,totalInstallments:list.length,owner:x.owner,installments:list });
  });
}


function mergeClientCatalog(financialClients, catalog) {
  const byKey = new Map();
  const keyOf = c => normalizeText(c.clientId || c.cpfCnpj || c.name || c.client);
  financialClients.forEach(c => byKey.set(keyOf(c), c));
  for (const raw of catalog) {
    const key = keyOf(raw);
    if (!key) continue;
    const existing = byKey.get(key);
    if (existing) {
      existing.cpfCnpj ||= raw.cpfCnpj || "";
      existing.phone ||= raw.phone || "";
      existing.email ||= raw.email || "";
      continue;
    }
    const client = {
      id: raw.clientId || key,
      code: raw.clientId || "—",
      name: raw.client || "Cliente não identificado",
      cpfCnpj: raw.cpfCnpj || "",
      phone: raw.phone || "",
      email: raw.email || "",
      work: "Sem título financeiro",
      enterprise: "Sem título financeiro",
      block: "—",
      unit: "—",
      contract: "Sem contrato",
      saleDate: null,
      contractValue: 0,
      totalInstallments: 0,
      owner: "Não definido",
      installments: [],
      paidValue: 0,
      balance: 0,
      overdueValue: 0,
      toDueValue: 0,
      paidInstallments: 0,
      openInstallments: 0,
      overdueInstallments: 0,
      lastPaidDate: null,
      nextDueDate: null,
      financialStatus: "Sem movimentação",
      contractStatus: "Sem título",
      paidPercent: 0,
      delinquencyPercent: 0,
      firstOpenDueDate: null,
      oldestDueDate: null,
      latestOverdueDate: null,
      maxDaysLate: 0,
      avgDaysLate: 0,
      lastContact: "—",
      nextAction: "—",
      negotiationStatus: "Sem pendência",
      notes: "Cliente cadastrado sem título localizado na fonte financeira.",
      riskScore: 0,
      riskLevel: "Baixo"
    };
    financialClients.push(client);
    byKey.set(key, client);
  }
  return financialClients;
}

function populateFilters() {
  fillSelect("workFilter", [...new Set(state.clients.map(x=>x.work).filter(Boolean))].sort());
  fillSelect("agingFilter", AGING_ORDER);
  fillSelect("ownerFilter", [...new Set(state.clients.map(x=>x.owner).filter(Boolean))].sort());
}
function fillSelect(id, values) {
  const select = document.getElementById(id); const first = select.options[0];
  select.innerHTML = ""; select.append(first);
  values.forEach(v=>{ const o=document.createElement("option");o.value=v;o.textContent=v;select.append(o); });
}

function applyFilters() {
  const query = normalizeText(document.getElementById("searchFilter").value);
  const work = document.getElementById("workFilter").value;
  const aging = document.getElementById("agingFilter").value;
  const owner = document.getElementById("ownerFilter").value;
  const status = document.getElementById("statusFilter").value;
  state.filteredClients = state.clients.filter(c => {
    const haystack = normalizeText([c.name,c.cpfCnpj,c.contract,c.unit,c.work,c.enterprise].join(" "));
    const hasAging = !aging || c.installments.some(i=>i.aging===aging);
    return (!query || haystack.includes(query)) && (!work || c.work===work) && (!owner || c.owner===owner) && (!status || c.financialStatus===status) && hasAging;
  });
  const allowedContracts = new Set(state.filteredClients.map(c=>c.contract));
  state.filteredInstallments = state.installments.filter(i=>allowedContracts.has(i.contract) && (!aging || i.aging===aging));
  state.pages = { clients:1, delinquency:1, installments:1 };
  updateFilterSummary(); renderAll();
}

function updateFilterSummary() {
  const fields = ["searchFilter","workFilter","agingFilter","ownerFilter","statusFilter"];
  const active = fields.filter(id=>document.getElementById(id).value).length;
  document.getElementById("recordCount").textContent = `${CONFIG.number.format(state.filteredClients.length)} clientes • ${CONFIG.number.format(state.filteredInstallments.length)} parcelas`;
  document.getElementById("filterMessage").textContent = active ? `${active} filtro${active>1?"s":""} aplicado${active>1?"s":""}` : "Sem filtros aplicados";
}

function aggregate(clients = state.filteredClients, installments = state.filteredInstallments) {
  const totalPortfolio = clients.reduce((s,x)=>s+x.contractValue,0);
  const received = clients.reduce((s,x)=>s+x.paidValue,0);
  const overdue = clients.reduce((s,x)=>s+x.overdueValue,0);
  const toDue = clients.reduce((s,x)=>s+x.toDueValue,0);
  const open = overdue + toDue;
  const overdueInstallments = installments.filter(x=>x.balance>0 && x.dueDate && new Date(x.dueDate)<TODAY);
  const delinquentClients = clients.filter(x=>x.overdueValue>0);
  const avgDaysLate = overdueInstallments.length ? overdueInstallments.reduce((s,x)=>s+x.daysLate,0)/overdueInstallments.length : 0;
  const recoveredLate = installments.filter(x=>x.status==="Paga" && daysBetween(TODAY,new Date(x.dueDate))>0).reduce((s,x)=>s+x.receivedValue,0);
  const recoveredDenom = recoveredLate + overdue;
  return { totalPortfolio,received,overdue,toDue,open,overdueInstallments,delinquentClients,avgDaysLate,
    recoveryRate: recoveredDenom ? recoveredLate/recoveredDenom*100 : 0,
    delinquencyRate: open ? overdue/open*100 : 0,
    clientDelinquencyRate: clients.filter(x=>x.totalInstallments>0).length ? delinquentClients.length/clients.filter(x=>x.totalInstallments>0).length*100 : 0,
    avgTicket: clients.filter(x=>x.contractValue>0).length ? totalPortfolio/clients.filter(x=>x.contractValue>0).length : 0,
    avgInstallment: installments.length ? installments.reduce((s,x)=>s+x.originalValue,0)/installments.length : 0,
    works: new Set(clients.map(x=>x.work)).size,
    units: new Set(clients.map(x=>`${x.work}-${x.unit}`)).size
  };
}

function renderAll() {
  renderKpis(); renderEvolution(); renderPortfolioDonut(); renderWorkChart(); renderAgingChart(); renderTopClients(); renderInsights(); renderAgenda();
  renderClientsTable(); renderDelinquency(); renderInstallments(); renderAlerts(); renderQuality(); updateAlertBadge();
}

function renderKpis() {
  const a = aggregate();
  const items = [
    ["Carteira total",formatCurrency(a.totalPortfolio),"Contratos ativos","▣","#3c78d8","#edf4ff"],
    ["Total recebido",formatCurrency(a.received),`${percent(a.totalPortfolio?a.received/a.totalPortfolio*100:0)} da carteira`,"↓","#1e9b67","#eaf8f2"],
    ["Saldo a receber",formatCurrency(a.open),`${formatCurrency(a.toDue)} ainda a vencer`,"↗","#d99614","#fff8e8"],
    ["Valor vencido",formatCurrency(a.overdue),`${percent(a.delinquencyRate)} do saldo em aberto`,"!","#d84a4a","#fff0f0"],
    ["Clientes",CONFIG.number.format((state.dataMode === "database" && !["searchFilter","workFilter","agingFilter","ownerFilter","statusFilter"].some(id=>document.getElementById(id).value) && state.meta.registeredClientCount != null) ? state.meta.registeredClientCount : state.filteredClients.length),`${state.filteredClients.length} com títulos • ${a.delinquentClients.length} inadimplentes`,"◎","#7d5bd6","#f1edff"],
    ["Obras / unidades",`${a.works} / ${a.units}`,"Escopo filtrado","⌂","#3c78d8","#edf4ff"],
    ["Prazo médio",`${Math.round(a.avgDaysLate)} dias`,"Das parcelas vencidas","◷","#d99614","#fff8e8"],
    ["Índice de recuperação",percent(a.recoveryRate),"Valores vencidos recuperados","✓","#1e9b67","#eaf8f2"]
  ];
  document.getElementById("kpiGrid").innerHTML = items.map(([label,value,foot,icon,color,soft])=>`<article class="kpi-card" style="--accent:${color};--accent-soft:${soft}"><div class="kpi-top"><span class="kpi-label">${label}</span><span class="kpi-icon">${icon}</span></div><strong class="kpi-value">${value}</strong><span class="kpi-foot">${foot}</span></article>`).join("");
}

function renderEvolution() {
  const months = Array.from({length:12},(_,i)=>addMonths(new Date(TODAY.getFullYear(),TODAY.getMonth(),1),i-11));
  const data = months.map(m=>{
    const y=m.getFullYear(),mo=m.getMonth();
    const list=state.filteredInstallments.filter(x=>{const d=new Date(x.dueDate);return d.getFullYear()===y&&d.getMonth()===mo;});
    return {label:CONFIG.month.format(m).replace(".",""),received:list.reduce((s,x)=>s+x.receivedValue,0),overdue:list.filter(x=>x.balance>0&&x.dueDate&&new Date(x.dueDate)<TODAY).reduce((s,x)=>s+x.balance,0)};
  });
  const max=Math.max(1,...data.flatMap(x=>[x.received,x.overdue])); const w=900,h=230,pad={l:45,r:15,t:15,b:30}; const plotH=h-pad.t-pad.b; const group=(w-pad.l-pad.r)/data.length; const bar=Math.min(18,group*.27);
  const grid=Array.from({length:5},(_,i)=>{const y=pad.t+plotH*i/4;const val=max*(1-i/4);return `<line x1="${pad.l}" y1="${y}" x2="${w-pad.r}" y2="${y}" class="chart-grid-line"/><text x="2" y="${y+3}" class="chart-axis-label">${shortMoney(val)}</text>`}).join("");
  const bars=data.map((d,i)=>{const x=pad.l+i*group+group/2;const rh=d.received/max*plotH;const oh=d.overdue/max*plotH;return `<g><rect class="chart-bar-received" x="${x-bar-1}" y="${pad.t+plotH-rh}" width="${bar}" height="${rh}" rx="3"><title>Recebido: ${formatCurrency(d.received,true)}</title></rect><rect class="chart-bar-overdue" x="${x+1}" y="${pad.t+plotH-oh}" width="${bar}" height="${oh}" rx="3"><title>Vencido: ${formatCurrency(d.overdue,true)}</title></rect><text x="${x}" y="${h-9}" text-anchor="middle" class="chart-axis-label">${d.label}</text></g>`}).join("");
  document.getElementById("evolutionChart").innerHTML=`<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">${grid}${bars}</svg>`;
}
function shortMoney(v){if(v>=1e6)return `R$ ${(v/1e6).toFixed(1)}M`;if(v>=1e3)return `R$ ${(v/1e3).toFixed(0)}k`;return `R$ ${Math.round(v)}`;}

function renderPortfolioDonut(){const a=aggregate();const total=Math.max(1,a.received+a.toDue+a.overdue);const p1=a.received/total*100,p2=a.toDue/total*100;const bg=`conic-gradient(var(--green) 0 ${p1}%, var(--blue) ${p1}% ${p1+p2}%, var(--red) ${p1+p2}% 100%)`;document.getElementById("portfolioDonut").innerHTML=`<div class="donut-layout"><div class="donut" style="background:${bg}"><div class="donut-center"><strong>${percent(a.delinquencyRate)}</strong><span>inadimplência</span></div></div><div class="donut-legend">${[["var(--green)","Recebido",a.received],["var(--blue)","A vencer",a.toDue],["var(--red)","Vencido",a.overdue]].map(x=>`<div class="legend-row"><i style="background:${x[0]}"></i><span>${x[1]}</span><strong>${shortMoney(x[2])}</strong></div>`).join("")}</div></div>`;}

function groupSum(list,key,value){return Object.entries(list.reduce((a,x)=>{const k=x[key]||"Não informado";a[k]=(a[k]||0)+(typeof value==="function"?value(x):x[value]||0);return a;},{})).sort((a,b)=>b[1]-a[1]);}
function renderBars(target,data,colorClass="",limit=6){const max=Math.max(1,...data.map(x=>x[1]));document.getElementById(target).innerHTML=`<div class="horizontal-bars">${data.slice(0,limit).map(([label,val])=>`<div><div class="bar-row-head"><span title="${escapeHtml(label)}">${escapeHtml(label)}</span><strong>${shortMoney(val)}</strong></div><div class="bar-track"><div class="bar-fill ${colorClass}" style="width:${val/max*100}%"></div></div></div>`).join("") || '<div class="empty-state"><div><strong>Sem dados</strong>Nenhum registro para os filtros atuais.</div></div>'}</div>`;}
function renderWorkChart(){renderBars("workChart",groupSum(state.filteredClients,"work","overdueValue"),"red",5);}
function renderAgingChart(){const overdue=state.filteredInstallments.filter(x=>x.balance>0&&AGING_ORDER.includes(x.aging));const groups=AGING_ORDER.map(a=>[a,overdue.filter(x=>x.aging===a).reduce((s,x)=>s+x.balance,0)]).filter(x=>x[1]>0);renderBars("agingChart",groups,"amber",7);}
function renderTopClients(){const rows=[...state.filteredClients].filter(x=>x.overdueValue>0).sort((a,b)=>b.overdueValue-a.overdueValue).slice(0,6);document.getElementById("topClients").innerHTML=rows.map((c,i)=>`<div class="top-client-row"><span class="rank">${i+1}</span><div><strong>${escapeHtml(c.name)}</strong><span>${escapeHtml(c.work)} • ${c.maxDaysLate} dias</span></div><b>${shortMoney(c.overdueValue)}</b></div>`).join("") || '<div class="empty-state"><div><strong>Carteira sem atrasos</strong>Nenhum cliente inadimplente.</div></div>';}

function renderInsights(){const a=aggregate();const topWork=groupSum(state.filteredClients,"work","overdueValue")[0];const severe=state.filteredClients.filter(x=>x.maxDaysLate>90);const noContact=state.filteredClients.filter(x=>x.overdueValue>0&&x.negotiationStatus==="Sem contato");const highConcentration=[...state.filteredClients].sort((a,b)=>b.overdueValue-a.overdueValue).slice(0,5).reduce((s,x)=>s+x.overdueValue,0);const insights=[
  ["!","Concentração financeira",a.overdue?`Os cinco maiores devedores concentram ${percent(highConcentration/a.overdue*100)} do valor vencido.`:"Não há saldo vencido no recorte."],
  ["⌂","Obra mais exposta",topWork?`${topWork[0]} possui ${formatCurrency(topWork[1])} em atraso.`:"Nenhuma obra com exposição vencida."],
  ["◷","Casos severos",`${severe.length} cliente(s) ultrapassaram 90 dias de atraso e exigem avaliação prioritária.`],
  ["☎","Cobrança pendente",`${noContact.length} cliente(s) inadimplentes estão registrados sem contato recente.`]
];document.getElementById("insightsList").innerHTML=insights.map(x=>`<div class="insight-item"><span class="insight-icon">${x[0]}</span><div><strong>${x[1]}</strong><p>${x[2]}</p></div></div>`).join("");}
function renderAgenda(){const list=[...state.filteredClients].filter(x=>x.overdueValue>0).sort((a,b)=>parseBrDate(a.nextAction)-parseBrDate(b.nextAction)).slice(0,6);document.getElementById("agendaList").innerHTML=list.map(c=>`<div class="timeline-item"><span class="timeline-dot"></span><time>${c.nextAction}</time><strong>${escapeHtml(c.name)}</strong><p>${escapeHtml(c.negotiationStatus)} • ${formatCurrency(c.overdueValue)}</p></div>`).join("")||'<div class="empty-state"><div><strong>Agenda livre</strong>Sem ações de cobrança pendentes.</div></div>';}
function parseBrDate(s){if(!s||s==="—")return Infinity;const [d,m,y]=s.split("/");return new Date(+y,+m-1,+d);}

const clientColumns=[
  ["name","Cliente",c=>`<span class="cell-primary">${escapeHtml(c.name)}</span><span class="cell-secondary">${escapeHtml(c.cpfCnpj)}</span>`],
  ["work","Obra / Unidade",c=>`<span class="cell-primary">${escapeHtml(c.work)}</span><span class="cell-secondary">${c.block} • ${c.unit}</span>`],
  ["contract","Contrato",c=>`${c.contract}`],["contractValue","Valor contrato",c=>formatCurrency(c.contractValue,true)],
  ["paidValue","Valor pago",c=>formatCurrency(c.paidValue,true)],["overdueValue","Valor vencido",c=>`<strong style="color:${c.overdueValue?'var(--red)':'var(--green)'}">${formatCurrency(c.overdueValue,true)}</strong>`],
  ["toDueValue","A vencer",c=>formatCurrency(c.toDueValue,true)],["overdueInstallments","Parcelas vencidas",c=>c.overdueInstallments],
  ["nextDueDate","Próximo vencimento",c=>formatDate(c.nextDueDate)],["financialStatus","Situação",c=>statusBadge(c.financialStatus)],
  ["paidPercent","Quitação",c=>`<div class="progress-cell"><div class="progress-head"><span>Progresso</span><b>${percent(c.paidPercent)}</b></div><div class="progress-track"><i style="width:${clamp(c.paidPercent,0,100)}%"></i></div></div>`],
  ["owner","Responsável",c=>escapeHtml(c.owner)]
];
function statusBadge(status){const cls=status==="Adimplente"?"green":status==="Inadimplente"?"red":status==="A vencer"?"blue":"gray";return `<span class="badge ${cls}">${escapeHtml(status)}</span>`;}
function riskBadge(level){const cls=level==="Crítico"?"red":level==="Alto"?"amber":level==="Moderado"?"blue":"green";return `<span class="badge ${cls}">${level}</span>`;}
function renderClientsTable(){const a=aggregate();document.getElementById("clientSummary").innerHTML=`<span><strong>${state.filteredClients.length}</strong> clientes</span><span><strong>${formatCurrency(a.totalPortfolio)}</strong> carteira</span><span><strong>${formatCurrency(a.overdue)}</strong> vencido</span><span><strong>${percent(a.delinquencyRate)}</strong> inadimplência</span>`;renderTable("clientsTable",state.filteredClients,clientColumns,"clients");}

function renderTable(tableId,data,columns,pageKey){const page=state.pages[pageKey]||1;const start=(page-1)*CONFIG.pageSize;const rows=data.slice(start,start+CONFIG.pageSize);const table=document.getElementById(tableId);table.querySelector("thead").innerHTML=`<tr>${columns.map(c=>`<th data-sort="${c[0]}" data-table="${pageKey}">${c[1]}</th>`).join("")}</tr>`;table.querySelector("tbody").innerHTML=rows.map(row=>`<tr>${columns.map(c=>`<td>${c[2](row)}</td>`).join("")}</tr>`).join("")||`<tr><td colspan="${columns.length}"><div class="empty-state"><div><strong>Nenhum registro encontrado</strong>Revise os filtros aplicados.</div></div></td></tr>`;table.querySelectorAll("th").forEach(th=>th.addEventListener("click",()=>sortData(th.dataset.table,th.dataset.sort)));renderPagination(`${pageKey}Pagination`,data.length,pageKey);}
function renderPagination(id,total,key){const el=document.getElementById(id);if(!el)return;const pages=Math.max(1,Math.ceil(total/CONFIG.pageSize));const current=state.pages[key]||1;const nums=[];for(let p=Math.max(1,current-2);p<=Math.min(pages,current+2);p++)nums.push(p);el.innerHTML=`<span>Mostrando ${total?((current-1)*CONFIG.pageSize+1):0}–${Math.min(current*CONFIG.pageSize,total)} de ${total}</span><button data-page="${Math.max(1,current-1)}">‹</button>${nums.map(p=>`<button data-page="${p}" class="${p===current?'active':''}">${p}</button>`).join("")}<button data-page="${Math.min(pages,current+1)}">›</button>`;el.querySelectorAll("button").forEach(b=>b.addEventListener("click",()=>{state.pages[key]=+b.dataset.page;key==="clients"?renderClientsTable():key==="delinquency"?renderDelinquencyTable():renderInstallmentsTable();}));}
function sortData(key,field){const target=key==="installments"?state.filteredInstallments:state.filteredClients;const current=state.sorting[key];const direction=current?.field===field&&current.direction==="asc"?"desc":"asc";state.sorting[key]={field,direction};target.sort((a,b)=>{let av=a[field],bv=b[field];if(av==null)return 1;if(bv==null)return -1;if(typeof av==="string"){av=normalizeText(av);bv=normalizeText(bv);}return (av>bv?1:av<bv?-1:0)*(direction==="asc"?1:-1);});key==="clients"?renderClientsTable():key==="delinquency"?renderDelinquencyTable():renderInstallmentsTable();}

function renderDelinquency(){const clients=state.filteredClients.filter(x=>x.overdueValue>0);const total=clients.reduce((s,x)=>s+x.overdueValue,0);const critical=clients.filter(x=>x.riskLevel==="Crítico");const avg=clients.length?clients.reduce((s,x)=>s+x.avgDaysLate,0)/clients.length:0;document.getElementById("riskSummary").innerHTML=[
  ["Clientes inadimplentes",clients.length,"com saldo vencido"],["Exposição total",formatCurrency(total),"saldo principal"],["Risco crítico",critical.length,"exigem prioridade"],["Atraso médio",`${Math.round(avg)} dias`,"por cliente"]
].map(x=>`<div class="risk-card"><span>${x[0]}</span><strong>${x[1]}</strong><small>${x[2]}</small></div>`).join("");renderRiskMatrix(clients);renderRiskRanking(clients);renderDelinquencyTable();}
function renderRiskMatrix(clients){const maxValue=Math.max(1,...clients.map(x=>x.overdueValue));document.getElementById("riskMatrix").innerHTML=`<span class="matrix-label-y">VALOR VENCIDO</span><span class="matrix-label-x">TEMPO DE ATRASO</span>${clients.slice(0,40).map(c=>`<span class="risk-dot" style="left:${clamp(c.maxDaysLate/240*96,2,96)}%;bottom:${clamp(c.overdueValue/maxValue*94,3,94)}%;background:${riskColor(c.riskLevel)}" title="${escapeHtml(c.name)} • ${formatCurrency(c.overdueValue)} • ${c.maxDaysLate} dias"></span>`).join("")}`;}
function riskColor(l){return l==="Crítico"?"#d84a4a":l==="Alto"?"#d99614":l==="Moderado"?"#3c78d8":"#1e9b67";}
function renderRiskRanking(clients){const rows=[...clients].sort((a,b)=>b.riskScore-a.riskScore).slice(0,8);document.getElementById("riskRanking").innerHTML=rows.map((c,i)=>`<div class="ranking-item"><span class="rank">${i+1}</span><div><strong>${escapeHtml(c.name)} ${riskBadge(c.riskLevel)}</strong><p>${formatCurrency(c.overdueValue)} • ${c.maxDaysLate} dias • ${c.overdueInstallments} parcela(s)</p></div><span class="score">${c.riskScore}</span></div>`).join("")||'<div class="empty-state"><div><strong>Sem risco identificado</strong>Não há clientes inadimplentes.</div></div>';}
const delinquencyColumns=[
  ["name","Cliente",c=>`<span class="cell-primary">${escapeHtml(c.name)}</span><span class="cell-secondary">${escapeHtml(c.cpfCnpj)}</span>`],
  ["work","Obra / Unidade",c=>`${escapeHtml(c.work)}<span class="cell-secondary">${c.block} • ${c.unit}</span>`],["contract","Contrato",c=>c.contract],
  ["overdueValue","Valor em atraso",c=>`<strong style="color:var(--red)">${formatCurrency(c.overdueValue,true)}</strong>`],["overdueInstallments","Parcelas",c=>c.overdueInstallments],
  ["maxDaysLate","Maior atraso",c=>`${c.maxDaysLate} dias`],["avgDaysLate","Média atraso",c=>`${Math.round(c.avgDaysLate)} dias`],["delinquencyPercent","% contrato",c=>percent(c.delinquencyPercent)],
  ["riskLevel","Risco",c=>riskBadge(c.riskLevel)],["owner","Responsável",c=>escapeHtml(c.owner)],["lastContact","Último contato",c=>c.lastContact],["nextAction","Próxima ação",c=>c.nextAction],["negotiationStatus","Negociação",c=>`<span class="badge gray">${escapeHtml(c.negotiationStatus)}</span>`]
];
function renderDelinquencyTable(){renderTable("delinquencyTable",state.filteredClients.filter(x=>x.overdueValue>0),delinquencyColumns,"delinquency");}

const installmentColumns=[
  ["client","Cliente",x=>`<span class="cell-primary">${escapeHtml(x.client)}</span><span class="cell-secondary">${escapeHtml(x.cpfCnpj)}</span>`],["work","Obra / Unidade",x=>`${escapeHtml(x.work)}<span class="cell-secondary">${x.block} • ${x.unit}</span>`],
  ["contract","Contrato",x=>x.contract],["installment","Parcela",x=>`${x.installment} • ${x.type}`],["dueDate","Vencimento",x=>formatDate(x.dueDate)],["originalValue","Valor original",x=>formatCurrency(x.originalValue,true)],
  ["receivedValue","Recebido parcial",x=>formatCurrency(x.receivedValue,true)],["balance","Saldo",x=>`<strong style="color:var(--red)">${formatCurrency(x.balance,true)}</strong>`],["daysLate","Dias em atraso",x=>`${x.daysLate} dias`],
  ["aging","Faixa",x=>agingBadge(x.aging)],["collectionStatus","Cobrança",x=>`<span class="badge gray">${escapeHtml(x.collectionStatus)}</span>`],["owner","Responsável",x=>escapeHtml(x.owner)],["lastAction","Última ação",x=>x.lastAction]
];
function agingBadge(a){const cls=a.includes("Acima")||a.includes("91")?"red":a.includes("61")||a.includes("31")?"amber":a.includes("16")||a.includes("1 a")?"blue":a.includes("vencer")?"green":"gray";return `<span class="badge ${cls}">${escapeHtml(a)}</span>`;}
function renderInstallments(){const list=getOverdueInstallments();const total=list.reduce((s,x)=>s+x.balance,0);const partial=list.filter(x=>x.receivedValue>0);const avg=list.length?list.reduce((s,x)=>s+x.daysLate,0)/list.length:0;document.getElementById("installmentKpis").innerHTML=[
  ["Parcelas vencidas",list.length,"títulos em aberto"],["Saldo principal",formatCurrency(total),"sem encargos"],["Pagamentos parciais",partial.length,formatCurrency(partial.reduce((s,x)=>s+x.receivedValue,0))],["Atraso médio",`${Math.round(avg)} dias`,"da base filtrada"]
].map(x=>`<div class="mini-kpi"><span>${x[0]}</span><strong>${x[1]}</strong><small>${x[2]}</small></div>`).join("");renderInstallmentsTable();}
function getOverdueInstallments(){return state.filteredInstallments.filter(x=>x.balance>0&&x.dueDate&&new Date(x.dueDate)<TODAY);}
function renderInstallmentsTable(){renderTable("installmentsTable",getOverdueInstallments(),installmentColumns,"installments");}

const ALERT_GROUPS=[
  {id:"preventive",label:"Próximos 15 dias",filter:x=>x.balance>0&&x.aging==="A vencer em até 15 dias",color:"#1e9b67"},
  {id:"initial",label:"Até 30 dias",filter:x=>x.balance>0&&["1 a 15 dias","16 a 30 dias"].includes(x.aging),color:"#3c78d8"},
  {id:"moderate",label:"31 a 60 dias",filter:x=>x.balance>0&&x.aging==="31 a 60 dias",color:"#d99614"},
  {id:"critical",label:"61 a 90 dias",filter:x=>x.balance>0&&x.aging==="61 a 90 dias",color:"#e56c2d"},
  {id:"severe",label:"Acima de 90 dias",filter:x=>x.balance>0&&["91 a 180 dias","Acima de 180 dias"].includes(x.aging),color:"#d84a4a"}
];
function renderAlerts(){const tabs=document.getElementById("alertTabs");tabs.innerHTML=ALERT_GROUPS.map(g=>{const count=state.filteredInstallments.filter(g.filter).length;return `<button class="alert-tab ${state.alertGroup===g.id?'active':''}" data-alert="${g.id}">${g.label}<b>${count}</b></button>`}).join("");tabs.querySelectorAll("button").forEach(b=>b.addEventListener("click",()=>{state.alertGroup=b.dataset.alert;renderAlerts();}));const group=ALERT_GROUPS.find(g=>g.id===state.alertGroup);const list=state.filteredInstallments.filter(group.filter).sort((a,b)=>state.alertGroup==="preventive"?new Date(a.dueDate)-new Date(b.dueDate):b.daysLate-a.daysLate);document.getElementById("alertBoard").innerHTML=list.map(x=>`<article class="alert-card ${state.reviewedAlerts.has(x.id)?'reviewed':''}" style="--accent:${group.color}"><div class="alert-card-head"><div><h3>${escapeHtml(x.client)}</h3><p>${escapeHtml(x.work)} • ${x.unit}</p></div>${agingBadge(x.aging)}</div><div class="alert-value">${formatCurrency(x.balance,true)}</div><div class="alert-meta"><span>Parcela<strong>${x.installment} • ${formatDate(x.dueDate)}</strong></span><span>${x.daysLate?"Atraso":"Vence em"}<strong>${x.daysLate||Math.abs(daysBetween(TODAY,new Date(x.dueDate)))} dias</strong></span><span>Responsável<strong>${escapeHtml(x.owner)}</strong></span><span>Status<strong>${escapeHtml(x.collectionStatus)}</strong></span></div><div class="alert-actions"><button data-copy="${escapeHtml(x.phone)}">Copiar contato</button><button class="primary" data-review="${x.id}">${state.reviewedAlerts.has(x.id)?'Reabrir':'Revisado'}</button></div></article>`).join("")||'<div class="empty-state card" style="grid-column:1/-1"><div><strong>Nenhum alerta nesta faixa</strong>A carteira não possui registros para o grupo selecionado.</div></div>';document.querySelectorAll("[data-copy]").forEach(b=>b.addEventListener("click",()=>navigator.clipboard?.writeText(b.dataset.copy).then(()=>toast("Contato copiado."))));document.querySelectorAll("[data-review]").forEach(b=>b.addEventListener("click",()=>toggleReviewed(b.dataset.review)));}
function toggleReviewed(id){state.reviewedAlerts.has(id)?state.reviewedAlerts.delete(id):state.reviewedAlerts.add(id);localStorage.setItem("siengeReviewedAlerts",JSON.stringify([...state.reviewedAlerts]));renderAlerts();updateAlertBadge();}
function updateAlertBadge(){const count=ALERT_GROUPS.reduce((s,g)=>s+state.filteredInstallments.filter(g.filter).filter(x=>!state.reviewedAlerts.has(x.id)).length,0);document.getElementById("alertBadge").textContent=count;}

function validateData(){const issues=[];const byType=[];const dupContracts=findDuplicates(state.clients.map(x=>x.contract));if(dupContracts.length)issues.push(makeIssue("Contrato duplicado",dupContracts.length,"Contratos aparecem mais de uma vez na carteira.",0));const noDoc=state.clients.filter(x=>!x.cpfCnpj);if(noDoc.length)issues.push(makeIssue("CPF/CNPJ ausente",noDoc.length,"Cadastros sem documento fiscal.",noDoc.reduce((s,x)=>s+x.balance,0)));const noContact=state.clients.filter(x=>!x.email||!x.phone);if(noContact.length)issues.push(makeIssue("Contato incompleto",noContact.length,"Clientes sem telefone ou e-mail.",noContact.reduce((s,x)=>s+x.overdueValue,0)));const noWork=state.clients.filter(x=>!x.work||!x.unit);if(noWork.length)issues.push(makeIssue("Obra ou unidade ausente",noWork.length,"Contratos sem vínculo completo.",noWork.reduce((s,x)=>s+x.balance,0)));const badValue=state.installments.filter(x=>x.originalValue<=0||x.receivedValue>x.originalValue*1.2);if(badValue.length)issues.push(makeIssue("Valor inconsistente",badValue.length,"Parcelas com valores inválidos ou recebimento superior ao título.",badValue.reduce((s,x)=>s+Math.abs(x.originalValue-x.receivedValue),0)));const noDue=state.installments.filter(x=>!x.dueDate||Number.isNaN(new Date(x.dueDate).getTime()));if(noDue.length)issues.push(makeIssue("Vencimento inválido",noDue.length,"Títulos sem data de vencimento válida.",noDue.reduce((s,x)=>s+x.balance,0)));const stale=state.clients.filter(x=>x.overdueValue>0&&x.negotiationStatus==="Sem contato");if(stale.length)issues.push(makeIssue("Cobrança sem contato",stale.length,"Inadimplentes sem ação de contato registrada.",stale.reduce((s,x)=>s+x.overdueValue,0)));return issues;}
function findDuplicates(arr){const seen=new Set(),dup=new Set();arr.forEach(x=>seen.has(x)?dup.add(x):seen.add(x));return [...dup];}
function makeIssue(type,count,description,impact){return{type,count,description,impact,recommendation:issueRecommendation(type)};}
function issueRecommendation(t){const m={"Contrato duplicado":"Revisar chaves de contrato e eliminar duplicidades antes da carga.","CPF/CNPJ ausente":"Completar o cadastro do cliente no Sienge.","Contato incompleto":"Atualizar telefone e e-mail para viabilizar a régua de cobrança.","Obra ou unidade ausente":"Vincular o título ao contrato, obra e unidade correspondentes.","Valor inconsistente":"Conferir valor original, baixas e pagamentos parciais.","Vencimento inválido":"Corrigir a data de vencimento do título.","Cobrança sem contato":"Registrar uma ação e definir o responsável pela tratativa."};return m[t]||"Revisar registro na origem.";}
function renderQuality(){const issues=validateData();const totalProblems=issues.reduce((s,x)=>s+x.count,0);const base=Math.max(1,state.clients.length+state.installments.length);const score=clamp(Math.round(100-totalProblems/base*100),0,100);const color=score>=90?"var(--green)":score>=75?"var(--amber)":"var(--red)";document.getElementById("qualityScore").innerHTML=`<div class="score-ring" style="background:conic-gradient(${color} 0 ${score}%,#eef1f3 ${score}% 100%)"><div><strong>${score}</strong><span>de 100</span></div></div><div class="quality-copy"><h3>${score>=90?'Base com boa confiabilidade':score>=75?'Base exige atenção':'Base com risco elevado'}</h3><p>A pontuação considera duplicidades, completude cadastral, consistência financeira, vencimentos e rastreabilidade das ações de cobrança. Corrija os registros na origem antes de utilizá-los em decisões críticas.</p><div class="quality-tags"><span class="badge green">${state.clients.length} clientes avaliados</span><span class="badge blue">${state.installments.length} parcelas avaliadas</span><span class="badge ${issues.length?'red':'green'}">${totalProblems} ocorrências</span></div></div>`;document.getElementById("issuesList").innerHTML=issues.map(x=>`<div class="issue-item"><span class="issue-icon">!</span><div><strong>${x.type}</strong><p>${x.description}</p></div><b>${x.count}</b></div>`).join("")||'<div class="empty-state"><div><strong>Nenhuma inconsistência</strong>A base passou pelas validações configuradas.</div></div>';renderCompleteness();const cols=[["type","Inconsistência",x=>`<span class="cell-primary">${x.type}</span><span class="cell-secondary">${x.description}</span>`],["count","Registros",x=>x.count],["impact","Impacto financeiro",x=>formatCurrency(x.impact,true)],["recommendation","Recomendação",x=>escapeHtml(x.recommendation)]];const table=document.getElementById("qualityTable");table.querySelector("thead").innerHTML=`<tr>${cols.map(c=>`<th>${c[1]}</th>`).join("")}</tr>`;table.querySelector("tbody").innerHTML=issues.map(x=>`<tr>${cols.map(c=>`<td>${c[2](x)}</td>`).join("")}</tr>`).join("")||`<tr><td colspan="4"><div class="empty-state"><div><strong>Sem inconsistências</strong>Nenhum item para apresentar.</div></div></td></tr>`;}
function renderCompleteness(){const fields=[['CPF/CNPJ','cpfCnpj'],['Telefone','phone'],['E-mail','email'],['Obra','work'],['Unidade','unit'],['Responsável','owner']];const data=fields.map(([label,key])=>[label,state.clients.length?state.clients.filter(x=>x[key]).length/state.clients.length*100:0]);document.getElementById("completenessChart").innerHTML=`<div class="completeness">${data.map(([l,p])=>`<div><div class="complete-row-head"><span>${l}</span><strong>${percent(p)}</strong></div><div class="complete-track"><i style="width:${p}%;background:${p>=95?'var(--green)':p>=80?'var(--amber)':'var(--red)'}"></i></div></div>`).join("")}</div>`;}

function parseCsv(text){const lines=text.replace(/^\uFEFF/,"").split(/\r?\n/).filter(Boolean);if(!lines.length)return[];const delimiter=(lines[0].match(/;/g)||[]).length>(lines[0].match(/,/g)||[]).length?";":",";const parseLine=line=>{const out=[];let cur="",quoted=false;for(let i=0;i<line.length;i++){const c=line[i];if(c==='"'&&line[i+1]==='"'){cur+='"';i++;}else if(c==='"')quoted=!quoted;else if(c===delimiter&&!quoted){out.push(cur.trim());cur="";}else cur+=c;}out.push(cur.trim());return out;};const headers=parseLine(lines[0]).map(normalizeText);return lines.slice(1).map(line=>{const vals=parseLine(line),obj={};headers.forEach((h,i)=>obj[h]=vals[i]??"");return obj;});}
function pick(row,...keys){for(const k of keys){const nk=normalizeText(k);if(row[nk]!==undefined&&row[nk]!=="")return row[nk];}return"";}
function parseDateFlexible(v){if(!v)return null;const s=String(v).trim();if(/^\d{2}\/\d{2}\/\d{4}$/.test(s)){const[d,m,y]=s.split("/");return new Date(+y,+m-1,+d).toISOString();}const d=new Date(s);return Number.isNaN(d.getTime())?null:d.toISOString();}
function importCsv(file){const reader=new FileReader();reader.onload=()=>{try{const rows=parseCsv(reader.result);if(!rows.length)throw new Error("Arquivo sem registros.");const installments=rows.map((r,i)=>{const client=pick(r,"cliente","nome do cliente","nome");const contract=pick(r,"contrato","numero do contrato")||`IMP-${i+1}`;const dueDate=parseDateFlexible(pick(r,"vencimento","data de vencimento"));const original=safeNumber(pick(r,"valororiginal","valor original","valor da parcela","valor"));const received=safeNumber(pick(r,"valorrecebido","valor recebido","valor pago"));const balance=Math.max(0,original-received);const daysLate=dueDate&&new Date(dueDate)<TODAY&&balance>0?daysBetween(TODAY,new Date(dueDate)):0;return{id:`${contract}-${pick(r,"parcela","numero da parcela")||i+1}`,clientId:pick(r,"codigo do cliente","codigocliente")||idFrom([client,contract]),client,cpfCnpj:pick(r,"cpfcnpj","cpf ou cnpj","documento"),phone:pick(r,"telefone","celular"),email:pick(r,"email","e-mail"),work:pick(r,"obra"),enterprise:pick(r,"empreendimento")||pick(r,"obra"),block:pick(r,"bloco"),unit:pick(r,"unidade"),contract,installment:pick(r,"parcela","numero da parcela")||i+1,type:pick(r,"tipo da parcela","tipo")||"Mensal",saleDate:parseDateFlexible(pick(r,"datavenda","data da venda")),issueDate:parseDateFlexible(pick(r,"dataemissao","data de emissao"))||dueDate,dueDate,originalValue:original,interest:safeNumber(pick(r,"juros")),fine:safeNumber(pick(r,"multa")),correction:safeNumber(pick(r,"correcao monetaria","correcao")),updatedValue:balance,receivedValue:received,balance,daysLate,aging:dueDate?getAging(dueDate,balance):"Sem vencimento",status:balance<=0?"Paga":daysLate>0?(received>0?"Pago parcialmente":"Vencida"):"A vencer",collectionStatus:pick(r,"statuscobranca","status da cobranca")|| (daysLate>0?"Sem contato":"Preventivo"),owner:pick(r,"responsavel","responsavel pela cobranca")||"Não definido",lastAction:pick(r,"ultima acao","ultimo contato")||"—",nextAction:pick(r,"proxima acao")||"—",notes:pick(r,"observacoes","observacao")||""};});if(!installments.some(x=>x.client&&x.dueDate&&x.originalValue>0))throw new Error("Não foi possível identificar cliente, vencimento e valor. Use o modelo CSV.");state.installments=installments;state.clients=rebuildClients(installments);localStorage.setItem("siengeDashboardData",JSON.stringify({installments}));populateFilters();resetFilters(false);toast(`${rows.length} registros importados com sucesso.`);document.getElementById("lastUpdate").textContent=`Importada em ${new Date().toLocaleTimeString("pt-BR",{hour:"2-digit",minute:"2-digit"})}`;}catch(err){toast(`Erro na importação: ${err.message}`);}};reader.readAsText(file,"UTF-8");}
function exportRows(rows,filename){if(!rows.length){toast("Não há registros para exportar.");return;}const keys=Object.keys(rows[0]).filter(k=>!["installments"].includes(k)&&typeof rows[0][k]!=="object");const lines=[keys.join(";"),...rows.map(r=>keys.map(k=>`"${String(r[k]??"").replace(/"/g,'""')}"`).join(";"))];const blob=new Blob(["\uFEFF"+lines.join("\n")],{type:"text/csv;charset=utf-8"});const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download=filename;a.click();URL.revokeObjectURL(a.href);toast("Arquivo CSV gerado.");}
function downloadTemplate(){const header="cliente;cpfCnpj;telefone;email;obra;empreendimento;bloco;unidade;contrato;dataVenda;parcela;vencimento;valorOriginal;valorRecebido;responsavel;statusCobranca;observacoes";const example='Cliente Exemplo;123.456.789-00;(19) 99999-9999;cliente@email.com;Residencial Exemplo;Empreendimento Exemplo;Bloco A;101;CTR-001;01/01/2026;1;10/08/2026;2500,00;0,00;Nome do responsável;Preventivo;Enviar lembrete';const blob=new Blob(["\uFEFF"+header+"\n"+example],{type:"text/csv;charset=utf-8"});const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download="modelo_importacao_sienge.csv";a.click();URL.revokeObjectURL(a.href);}

function switchTab(tab){state.currentTab=tab;document.querySelectorAll(".nav-item").forEach(b=>b.classList.toggle("active",b.dataset.tab===tab));document.querySelectorAll(".tab-content").forEach(s=>s.classList.toggle("active",s.id===tab));const titles={overview:"Visão geral da carteira",clients:"Clientes, obras e unidades",delinquency:"Inadimplência por cliente",installments:"Parcelas vencidas",alerts:"Alertas de cobrança",quality:"Qualidade dos dados"};document.getElementById("pageTitle").textContent=titles[tab];document.getElementById("sidebar").classList.remove("open");window.scrollTo({top:0,behavior:"smooth"});}
function resetFilters(render=true){["searchFilter","workFilter","agingFilter","ownerFilter","statusFilter"].forEach(id=>document.getElementById(id).value="");state.filteredClients=[...state.clients];state.filteredInstallments=[...state.installments];state.pages={clients:1,delinquency:1,installments:1};updateFilterSummary();if(render)renderAll();}
function toast(message){const el=document.getElementById("toast");el.textContent=message;el.classList.add("show");clearTimeout(toast.t);toast.t=setTimeout(()=>el.classList.remove("show"),3000);}

function initEvents(){
  document.querySelectorAll(".nav-item").forEach(b=>b.addEventListener("click",()=>switchTab(b.dataset.tab)));
  document.querySelectorAll("[data-go]").forEach(b=>b.addEventListener("click",()=>switchTab(b.dataset.go)));
  ["searchFilter","workFilter","agingFilter","ownerFilter","statusFilter"].forEach(id=>document.getElementById(id).addEventListener(id==="searchFilter"?"input":"change",debounce(applyFilters,120)));
  document.getElementById("resetFilters").addEventListener("click",()=>resetFilters());
  document.getElementById("refreshDatabase").addEventListener("click",refreshDatabase);
  const csvInput = document.getElementById("csvInput");
  if (csvInput) csvInput.addEventListener("change",e=>{if(e.target.files[0])importCsv(e.target.files[0]);e.target.value="";});
  document.getElementById("exportCsv").addEventListener("click",()=>exportRows(state.currentTab==="installments"?getOverdueInstallments():state.filteredClients,`dashboard_sienge_${state.currentTab}.csv`));
  document.getElementById("exportInstallments").addEventListener("click",()=>exportRows(getOverdueInstallments(),"parcelas_vencidas_sienge.csv"));
  document.getElementById("openHelp").addEventListener("click",()=>document.getElementById("helpModal").hidden=false);
  document.getElementById("closeHelp").addEventListener("click",()=>document.getElementById("helpModal").hidden=true);
  document.getElementById("helpModal").addEventListener("click",e=>{if(e.target.id==="helpModal")e.currentTarget.hidden=true;});
  document.getElementById("openSchemaReport").addEventListener("click",()=>window.open("/api/schema/discovery","_blank","noopener"));
  const downloadTemplateButton = document.getElementById("downloadTemplate");
  if (downloadTemplateButton) downloadTemplateButton.addEventListener("click",downloadTemplate);
  const retryDatabaseButton = document.getElementById("retryDatabase");
  if (retryDatabaseButton) retryDatabaseButton.addEventListener("click", async ()=>{
    document.getElementById("helpModal").hidden=true;
    await refreshDatabase();
  });
  document.getElementById("menuButton").addEventListener("click",()=>document.getElementById("sidebar").classList.toggle("open"));
  document.getElementById("runValidation").addEventListener("click",()=>{renderQuality();toast("Validação concluída.");});
  document.getElementById("markAllReviewed").addEventListener("click",()=>{ALERT_GROUPS.forEach(g=>state.filteredInstallments.filter(g.filter).forEach(x=>state.reviewedAlerts.add(x.id)));localStorage.setItem("siengeReviewedAlerts",JSON.stringify([...state.reviewedAlerts]));renderAlerts();updateAlertBadge();toast("Alertas marcados como revisados.");});
  document.getElementById("toggleColumns").addEventListener("click",()=>toast("A seleção de colunas pode ser personalizada no código do relatório."));
}
function debounce(fn,wait){let t;return(...args)=>{clearTimeout(t);t=setTimeout(()=>fn(...args),wait);};}

async function init(){
  document.getElementById("referenceDate").textContent=CONFIG.date.format(TODAY);
  initEvents();
  await loadData(false);
  populateFilters();
  resetFilters(false);
  renderAll();
}
document.addEventListener("DOMContentLoaded",()=>{init().catch(error=>{console.error(error);setConnectionState("error","Falha ao iniciar o dashboard",error.message);});});
