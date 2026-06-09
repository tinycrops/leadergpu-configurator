"use strict";

const state = {
  catalog: null,
  preset: "llm-inference",
};

const presets = {
  "llm-inference": { model: 70, precision: 0.55, gpus: 1, budget: 1200, headroom: 20, cuda: true, ecc: false },
  "fine-tuning": { model: 32, precision: 1.1, gpus: 1, budget: 2000, headroom: 30, cuda: true, ecc: false },
  training: { model: 70, precision: 4.4, gpus: 4, budget: 7000, headroom: 35, cuda: true, ecc: true },
  rendering: { model: 14, precision: 1.1, gpus: 1, budget: 800, headroom: 15, cuda: true, ecc: false },
  hpc: { model: 32, precision: 2.2, gpus: 2, budget: 5000, headroom: 35, cuda: true, ecc: true },
  custom: null,
};

const $ = (selector) => document.querySelector(selector);
const euro = (value) => value == null ? "—" : `€${Number(value).toLocaleString("en-US")}`;

function applyPreset(name) {
  state.preset = name;
  document.querySelectorAll(".preset").forEach((button) => button.classList.toggle("active", button.dataset.preset === name));
  const preset = presets[name];
  if (!preset) return;
  $("#model-size").value = String(preset.model);
  $("#precision").value = String(preset.precision);
  $("#min-gpus").value = String(preset.gpus);
  $("#budget").value = preset.budget;
  $("#headroom").value = preset.headroom;
  $("#require-cuda").checked = preset.cuda;
  $("#prefer-ecc").checked = preset.ecc;
  $("#headroom-output").textContent = `${preset.headroom}%`;
  rankAndRender();
}

function getInputs() {
  const modelB = Number($("#model-size").value);
  const bytesPerParam = Number($("#precision").value);
  const headroom = Number($("#headroom").value) / 100;
  const baseMemory = modelB * bytesPerParam;
  let multiplier = 1;
  if (state.preset === "fine-tuning") multiplier = 1.45;
  if (state.preset === "training") multiplier = 2.5;
  if (state.preset === "rendering") multiplier = 0.8;
  if (state.preset === "hpc") multiplier = 1.25;
  return {
    modelB,
    requiredVram: Math.max(8, baseMemory * multiplier * (1 + headroom)),
    minGpus: Number($("#min-gpus").value),
    budget: Number($("#budget").value) || Infinity,
    requireCuda: $("#require-cuda").checked,
    preferEcc: $("#prefer-ecc").checked,
    workload: state.preset,
  };
}

function configurationFor(offer, inputs) {
  const neededByMemory = Math.max(1, Math.ceil(inputs.requiredVram / offer.vram_per_gpu_gb));
  const count = Math.max(inputs.minGpus, neededByMemory, offer.gpu_count_min);
  if (count > offer.gpu_count_max) return null;
  const exactListedTotal = count === offer.gpu_count_min ? offer.monthly_total_eur : null;
  const estimatedPrice = exactListedTotal || (offer.monthly_per_gpu_eur ? offer.monthly_per_gpu_eur * count : offer.monthly_total_eur);
  return {
    count,
    totalVram: count * offer.vram_per_gpu_gb,
    price: estimatedPrice,
    priceEstimated: exactListedTotal == null && count !== offer.gpu_count_min,
  };
}

function scoreOffer(offer, inputs) {
  if (inputs.requireCuda && !offer.capabilities.supports_cuda) return null;
  const config = configurationFor(offer, inputs);
  if (!config) return null;

  const reasons = [];
  let score = 50;
  const memoryRatio = config.totalVram / inputs.requiredVram;
  if (memoryRatio >= 1 && memoryRatio <= 1.45) {
    score += 24;
    reasons.push("right-sized memory");
  } else if (memoryRatio > 1.45 && memoryRatio <= 2.5) {
    score += 15;
    reasons.push("ample memory");
  } else if (memoryRatio > 2.5) {
    score += 6;
    reasons.push("large memory reserve");
  } else {
    score -= 40;
  }

  if (config.price <= inputs.budget) {
    const budgetEfficiency = 1 - Math.min(1, config.price / inputs.budget);
    score += 10 + budgetEfficiency * 10;
    reasons.push("within budget");
  } else {
    score -= Math.min(35, ((config.price - inputs.budget) / inputs.budget) * 45);
    reasons.push("over budget");
  }

  if (inputs.preferEcc && offer.capabilities.ecc_memory) {
    score += 10;
    reasons.push("ECC / HBM memory");
  } else if (inputs.preferEcc) {
    score -= 8;
  }

  if (config.count > 1 && offer.capabilities.supports_nvlink) {
    score += 10;
    reasons.push("high-bandwidth interconnect");
  }

  if (inputs.workload === "rendering" && offer.capabilities.consumer_gpu) {
    score += 11;
    reasons.push("strong workstation value");
  }
  if (["training", "hpc"].includes(inputs.workload) && offer.capabilities.datacenter_gpu) {
    score += 9;
    reasons.push("datacenter class");
  }
  if (inputs.workload === "llm-inference" && offer.vram_per_gpu_gb >= 48) {
    score += 7;
    reasons.push("fewer model splits");
  }

  const pricePenalty = Math.log10(Math.max(1, config.price)) * 2;
  score -= pricePenalty;
  return { offer, config, score: Math.max(1, Math.min(99, Math.round(score))), reasons: reasons.slice(0, 3) };
}

function rankOffers(offers, inputs) {
  return offers.map((offer) => scoreOffer(offer, inputs)).filter(Boolean).sort((a, b) => b.score - a.score || a.config.price - b.config.price);
}

function rankAndRender() {
  if (!state.catalog) return;
  const inputs = getInputs();
  $("#requirement-summary").textContent = `~${Math.ceil(inputs.requiredVram)} GB target · ${inputs.minGpus}+ GPU`;
  const ranked = rankOffers(state.catalog.offers, inputs).slice(0, 5);
  $("#results").innerHTML = ranked.length ? ranked.map((item, index) => {
    const qualifier = item.config.priceEstimated ? "estimated" : item.offer.monthly_total_is_from ? "from" : "listed";
    return `
      <article class="result-card">
        <div class="rank">0${index + 1}</div>
        <div>
          <h3 class="result-name">${item.config.count}× ${item.offer.gpu}</h3>
          <div class="result-meta">${item.config.totalVram} GB aggregate VRAM · ${item.offer.ram} host RAM</div>
          <div class="reason-list">${item.reasons.map((reason) => `<span class="reason">${reason}</span>`).join("")}</div>
          <div class="fit-bar" aria-label="${item.score}% fit"><i style="width:${item.score}%"></i></div>
        </div>
        <div class="result-price">
          <b>${item.offer.monthly_total_is_from || item.config.priceEstimated ? "from " : ""}${euro(item.config.price)}</b>
          <small>${qualifier} / month · ${item.score}% fit</small>
          <a class="result-link" href="${item.offer.detail_url}" target="_blank" rel="noopener">View offer ↗</a>
        </div>
      </article>`;
  }).join("") : '<div class="loading-card">No configuration satisfies these constraints. Increase the budget or reduce the memory/GPU requirement.</div>';
}

function renderCatalog() {
  const query = $("#catalog-search").value.trim().toLowerCase();
  const sort = $("#catalog-sort").value;
  let offers = state.catalog.offers.filter((offer) => JSON.stringify(offer).toLowerCase().includes(query));
  offers = [...offers].sort((a, b) => {
    if (sort === "vram-desc") return b.vram_per_gpu_gb - a.vram_per_gpu_gb;
    if (sort === "gpu-desc") return b.gpu_count_max - a.gpu_count_max;
    if (sort === "name-asc") return a.gpu.localeCompare(b.gpu);
    return (a.monthly_total_eur || Infinity) - (b.monthly_total_eur || Infinity);
  });
  $("#catalog-body").innerHTML = offers.map((offer) => `
    <tr>
      <td><strong>${offer.gpu}</strong><small>${offer.category.split("—")[1]?.trim() || offer.category}</small></td>
      <td><strong>${offer.gpu_count_min === offer.gpu_count_max ? offer.gpu_count_min : `${offer.gpu_count_min}–${offer.gpu_count_max}`}×</strong><small>${offer.interconnect}</small></td>
      <td><strong>${offer.vram_per_gpu_gb} GB</strong><small>${offer.memory_type}</small></td>
      <td><strong>${offer.ram} RAM</strong><small>${offer.cpu}</small></td>
      <td class="price-cell">${offer.monthly_per_gpu_is_from ? "from " : ""}${euro(offer.monthly_per_gpu_eur)}</td>
      <td class="price-cell">${offer.monthly_total_is_from ? "from " : ""}${euro(offer.monthly_total_eur)}</td>
      <td><a class="table-link" href="${offer.detail_url}" target="_blank" rel="noopener">View ↗</a></td>
    </tr>`).join("");
}

async function loadCatalog() {
  try {
    const response = await fetch("data/leadergpu_offers.json", { cache: "no-cache" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    state.catalog = await response.json();
    const prices = state.catalog.offers.map((offer) => offer.monthly_total_eur).filter(Number.isFinite);
    $("#hero-offer-count").textContent = state.catalog.offer_count;
    $("#hero-price-range").textContent = `${euro(Math.min(...prices))}–${euro(Math.max(...prices))}`;
    const fetched = new Date(state.catalog.fetched_at);
    $("#hero-date").textContent = fetched.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
    $("#data-provenance").textContent = `Scraped ${fetched.toLocaleString()} · ${state.catalog.offer_count} offers · EUR/month · VAT excluded`;
    renderCatalog();
    rankAndRender();
  } catch (error) {
    $("#results").innerHTML = `<div class="loading-card">Could not load catalog data: ${error.message}</div>`;
    $("#data-provenance").textContent = "Catalog data unavailable.";
  }
}

document.querySelectorAll(".preset").forEach((button) => button.addEventListener("click", () => applyPreset(button.dataset.preset)));
$("#workload-form").addEventListener("submit", (event) => { event.preventDefault(); rankAndRender(); });
$("#workload-form").addEventListener("input", (event) => {
  if (event.target.id === "headroom") $("#headroom-output").textContent = `${event.target.value}%`;
  if (!event.target.closest(".primary-button")) {
    state.preset = "custom";
    document.querySelectorAll(".preset").forEach((button) => button.classList.toggle("active", button.dataset.preset === "custom"));
    rankAndRender();
  }
});
$("#catalog-search").addEventListener("input", renderCatalog);
$("#catalog-sort").addEventListener("change", renderCatalog);

loadCatalog();

if (typeof module !== "undefined") module.exports = { configurationFor, scoreOffer, rankOffers };

