"use strict";

const state = { catalog: null, preset: "llm-inference" };
const $ = (selector) => document.querySelector(selector);
const money = (value) => `$${Number(value).toLocaleString("en-US", { minimumFractionDigits: value < 10 ? 2 : 0, maximumFractionDigits: value < 10 ? 2 : 0 })}`;

const presets = {
  "llm-inference": { model: 70, precision: 0.55, gpus: 1, hours: 6, headroom: 20, description: "Run a 70B language model for an evening of local API experiments" },
  "fine-tuning": { model: 32, precision: 1.1, gpus: 1, hours: 12, headroom: 30, description: "Fine-tune a 32B model with QLoRA on a private dataset" },
  training: { model: 70, precision: 4.4, gpus: 8, hours: 72, headroom: 35, description: "Train a 70B model across eight GPUs for three days" },
  rendering: { model: 14, precision: 1.1, gpus: 1, hours: 4, headroom: 15, description: "Render a batch of high-resolution video and image assets" },
};

function inferJobDescription(text) {
  const lower = text.toLowerCase();
  const inferred = {};
  const model = lower.match(/(\d+(?:\.\d+)?)\s*b(?:illion)?\b/);
  if (model) {
    const size = Number(model[1]);
    inferred.model = [8, 14, 32, 70, 120, 200].find((value) => size <= value) || 200;
  }
  const gpuCount = lower.match(/(\d+)\s*(?:x\s*)?(?:gpu|gpus)/);
  if (gpuCount) inferred.gpus = [1, 2, 4, 8].reduce((best, value) => Math.abs(value - Number(gpuCount[1])) < Math.abs(best - Number(gpuCount[1])) ? value : best, 1);
  const hours = lower.match(/(\d+(?:\.\d+)?)\s*(hour|hours|hr|hrs)\b/);
  const days = lower.match(/(\d+(?:\.\d+)?)\s*(day|days)\b/);
  if (hours) inferred.hours = Number(hours[1]);
  else if (days) inferred.hours = Number(days[1]) * 24;
  if (/(4[\s-]?bit|int4|qlora)/.test(lower)) inferred.precision = 0.55;
  else if (/(8[\s-]?bit|int8)/.test(lower)) inferred.precision = 1.1;
  else if (/(fp16|bf16|half precision)/.test(lower)) inferred.precision = 2.2;
  else if (/fp32/.test(lower)) inferred.precision = 4.4;
  if (/(fine.?tun|qlora|lora)/.test(lower)) inferred.workload = "fine-tuning";
  else if (/(train|pretrain)/.test(lower)) inferred.workload = "training";
  else if (/(render|image|video|diffusion|flux)/.test(lower)) inferred.workload = "rendering";
  else if (/(infer|serve|api|chat|run|experiment)/.test(lower)) inferred.workload = "llm-inference";
  return inferred;
}

function applyInference(inferred) {
  if (inferred.workload) {
    state.preset = inferred.workload;
    document.querySelectorAll(".preset").forEach((button) => button.classList.toggle("active", button.dataset.preset === inferred.workload));
  }
  if (inferred.model) $("#model-size").value = inferred.model;
  if (inferred.precision) $("#precision").value = inferred.precision;
  if (inferred.gpus) $("#min-gpus").value = inferred.gpus;
  if (inferred.hours) $("#runtime-hours").value = inferred.hours;
}

function applyPreset(name) {
  state.preset = name;
  document.querySelectorAll(".preset").forEach((button) => button.classList.toggle("active", button.dataset.preset === name));
  const p = presets[name];
  $("#model-size").value = p.model;
  $("#precision").value = p.precision;
  $("#min-gpus").value = p.gpus;
  $("#runtime-hours").value = p.hours;
  $("#headroom").value = p.headroom;
  $("#headroom-output").textContent = `${p.headroom}%`;
  $("#job-description").value = p.description;
  rankAndRender();
}

function getInputs() {
  const modelB = Number($("#model-size").value);
  const bytes = Number($("#precision").value);
  const workloadMultiplier = state.preset === "fine-tuning" ? 1.45 : state.preset === "training" ? 2.5 : state.preset === "rendering" ? 0.8 : 1;
  return {
    requiredVram: Math.max(8, modelB * bytes * workloadMultiplier * (1 + Number($("#headroom").value) / 100)),
    count: Number($("#min-gpus").value),
    hours: Math.max(.1, Number($("#runtime-hours").value) || 1),
    managed: $("#prefer-managed").checked,
    marketplace: $("#allow-marketplace").checked,
    workload: state.preset,
  };
}

function fitOffer(offer, inputs) {
  if (!inputs.marketplace && offer.provider === "Vast.ai") return null;
  if (offer.billing_granularity === "month" && offer.gpu_count !== inputs.count) return null;
  const count = offer.billing_granularity === "month" ? offer.gpu_count : inputs.count;
  const totalVram = offer.vram_per_gpu_gb * count;
  if (totalVram < inputs.requiredVram) return null;

  const committedCost = offer.billing_granularity === "month"
    ? offer.hourly_usd * 730
    : offer.hourly_usd * count * inputs.hours;
  let score = 80;
  const reasons = [];
  const memoryRatio = totalVram / inputs.requiredVram;
  if (memoryRatio <= 1.4) { score += 12; reasons.push("right-sized VRAM"); }
  else if (memoryRatio <= 2.2) { score += 7; reasons.push("healthy headroom"); }
  else { score -= 5; reasons.push("extra capacity"); }

  if (offer.billing_granularity === "second") { score += 7; reasons.push("pay by the second"); }
  if (offer.service_model === "serverless" && inputs.managed) { score += 10; reasons.push("scales to zero"); }
  if (offer.provider === "Vast.ai") { score += 5; reasons.push("market median"); }
  if (offer.billing_granularity === "month" && inputs.hours < 500) { score -= 32; reasons.push("monthly commitment"); }
  if (inputs.workload === "training" && ["H100", "H200", "B200", "A100 80GB"].includes(offer.gpu)) { score += 8; reasons.push("training-class GPU"); }
  if (inputs.workload === "rendering" && offer.architecture !== "Hopper") { score += 4; reasons.push("render-friendly value"); }
  score -= Math.log10(Math.max(1, committedCost)) * 3;
  return { offer, count, totalVram, cost: committedCost, score: Math.round(Math.max(1, Math.min(99, score))), reasons: reasons.slice(0, 3) };
}

function rankOffers(offers, inputs) {
  return offers.map((offer) => fitOffer(offer, inputs)).filter(Boolean).sort((a, b) => b.score - a.score || a.cost - b.cost);
}

function rankAndRender() {
  if (!state.catalog) return;
  const inputs = getInputs();
  $("#requirement-summary").textContent = `~${Math.ceil(inputs.requiredVram)} GB VRAM · ${inputs.count} GPU · ${inputs.hours}h`;
  const ranked = rankOffers(state.catalog.offers, inputs).slice(0, 6);
  $("#results").innerHTML = ranked.length ? ranked.map((item, index) => {
    const scope = item.offer.price_scope === "gpu_only" ? " + CPU/RAM" : "";
    return `
      <article class="result-card">
        <div class="rank">0${index + 1}</div>
        <div>
          <div class="provider-kicker">${item.offer.provider} · ${item.offer.service_model}</div>
          <h3 class="result-name">${item.count}× ${item.offer.gpu}</h3>
          <div class="result-meta">${item.totalVram} GB VRAM · ${money(item.offer.hourly_usd)}/${item.offer.billing_granularity === "month" ? "server hr equivalent" : "GPU hr"}${scope}</div>
          <div class="reason-list">${item.reasons.map((reason) => `<span class="reason">${reason}</span>`).join("")}</div>
          <div class="fit-bar" aria-label="${item.score}% fit"><i style="width:${item.score}%"></i></div>
        </div>
        <div class="result-price">
          <b>${money(item.cost)}</b>
          <small>estimated job cost · ${item.score}% fit</small>
          <a class="launch-link" href="${item.offer.launch_url}" target="_blank" rel="noopener">Launch path ↗</a>
        </div>
      </article>`;
  }).join("") : '<div class="loading-card">No current offer fits this memory and GPU-count combination.</div>';

  const monthly = state.catalog.offers.find((offer) => offer.provider === "LeaderGPU" && offer.gpu === "RTX 4090" && offer.gpu_count === 1);
  const hourly = state.catalog.offers.filter((offer) => offer.gpu === "RTX 4090" && offer.provider !== "LeaderGPU").sort((a, b) => a.hourly_usd - b.hourly_usd)[0];
  if (monthly && hourly) {
    const monthlyBill = monthly.hourly_usd * 730;
    const shortBill = hourly.hourly_usd * inputs.hours;
    $("#idle-example").textContent = `${Math.round(monthlyBill / shortBill)}×`;
  }
}

function renderProviders() {
  const providers = [...new Set(state.catalog.offers.map((offer) => offer.provider))].sort();
  $("#provider-filter").innerHTML = '<option value="">All providers</option>' + providers.map((provider) => `<option>${provider}</option>`).join("");
  const counts = Object.fromEntries(providers.map((provider) => [provider, state.catalog.offers.filter((offer) => offer.provider === provider).length]));
  $("#provider-legend").innerHTML = providers.map((provider) => `<button type="button" data-provider="${provider}"><b>${provider}</b><span>${counts[provider]} offers</span></button>`).join("");
  $("#provider-legend").addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    $("#provider-filter").value = button.dataset.provider;
    renderCatalog();
  });
}

function renderCatalog() {
  if (!state.catalog) return;
  const query = $("#catalog-search").value.toLowerCase();
  const provider = $("#provider-filter").value;
  let offers = state.catalog.offers.filter((offer) =>
    (!provider || offer.provider === provider) &&
    `${offer.provider} ${offer.gpu} ${offer.service_model}`.toLowerCase().includes(query)
  );
  const sort = $("#catalog-sort").value;
  offers.sort((a, b) => sort === "vram-desc"
    ? b.total_vram_gb - a.total_vram_gb
    : sort === "provider-asc"
      ? a.provider.localeCompare(b.provider) || a.hourly_usd - b.hourly_usd
      : a.hourly_usd - b.hourly_usd
  );
  $("#catalog-body").innerHTML = offers.map((offer) => `
    <tr>
      <td><strong>${offer.provider}</strong><small>${offer.availability}</small></td>
      <td><strong>${offer.gpu_count > 1 ? `${offer.gpu_count}× ` : ""}${offer.gpu}</strong><small>${offer.architecture}</small></td>
      <td><strong>${offer.service_model}</strong><small>${offer.price_scope === "gpu_only" ? "GPU only" : "Instance / server"}</small></td>
      <td><strong>${offer.total_vram_gb} GB</strong><small>${offer.vram_per_gpu_gb} GB / GPU</small></td>
      <td class="price-cell"><strong>${offer.native_price}</strong>${offer.market_low_usd != null ? `<small>live low ${money(offer.market_low_usd)}/hr</small>` : `<small>${money(offer.hourly_usd)}/hr normalized</small>`}</td>
      <td class="price-cell"><strong>${money(offer.monthly_730h_usd)}</strong><small>at continuous use</small></td>
      <td><a class="table-link" href="${offer.launch_url}" target="_blank" rel="noopener">Launch ↗</a><a class="source-link" href="${offer.source_url}" target="_blank" rel="noopener">source</a></td>
    </tr>`).join("");
}

async function loadCatalog() {
  try {
    const response = await fetch("data/compute_offers.json", { cache: "no-cache" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    state.catalog = await response.json();
    $("#hero-provider-count").textContent = state.catalog.provider_count;
    $("#hero-offer-count").textContent = state.catalog.offer_count;
    const fetched = new Date(state.catalog.fetched_at);
    $("#hero-date").textContent = fetched.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
    $("#data-provenance").textContent = `Kaggle snapshot ${fetched.toLocaleString()} · ${state.catalog.offer_count} observations · 730h monthly normalization · EUR/USD ${state.catalog.eur_usd}`;
    renderProviders();
    renderCatalog();
    rankAndRender();
  } catch (error) {
    $("#results").innerHTML = `<div class="loading-card">Could not load compute index: ${error.message}</div>`;
  }
}

document.querySelectorAll(".preset").forEach((button) => button.addEventListener("click", () => applyPreset(button.dataset.preset)));
$("#workload-form").addEventListener("submit", (event) => {
  event.preventDefault();
  applyInference(inferJobDescription($("#job-description").value));
  rankAndRender();
});
$("#workload-form").addEventListener("input", (event) => {
  if (event.target.id === "headroom") $("#headroom-output").textContent = `${event.target.value}%`;
  if (event.target.id !== "job-description") rankAndRender();
});
$("#catalog-search").addEventListener("input", renderCatalog);
$("#provider-filter").addEventListener("change", renderCatalog);
$("#catalog-sort").addEventListener("change", renderCatalog);
loadCatalog();

if (typeof module !== "undefined") module.exports = { fitOffer, rankOffers, inferJobDescription };
