// app.js - Main Application Controller

import { getStats, getFeed, postAsk, getItemDetails, postScanTrigger } from './api.js';

// --- State Management ---
let currentFeedItems = [];
let selectedItemId = null;
let anchoredItemId = null;

// --- DOM Elements ---
const lastRunInfo = document.getElementById('lastRunInfo');
const statTotal = document.getElementById('statTotal');
const statHn = document.getElementById('statHn');
const statGithub = document.getElementById('statGithub');
const statRss = document.getElementById('statRss');
const statYoutube = document.getElementById('statYoutube');
const statWeb = document.getElementById('statWeb');

const filterSource = document.getElementById('filterSource');
const filterScore = document.getElementById('filterScore');
const filterHours = document.getElementById('filterHours');
const filterExcluded = document.getElementById('filterExcluded');
const feedContainer = document.getElementById('feedContainer');

const detailEmpty = document.getElementById('detailEmpty');
const detailView = document.getElementById('detailView');
const detailSource = document.getElementById('detailSource');
const detailRelevance = document.getElementById('detailRelevance');
const detailTime = document.getElementById('detailTime');
const detailTitle = document.getElementById('detailTitle');
const detailSummary = document.getElementById('detailSummary');
const detailReasons = document.getElementById('detailReasons');
const detailLink = document.getElementById('detailLink');
const btnAnchorAsk = document.getElementById('btnAnchorAsk');

const chatMessages = document.getElementById('chatMessages');
const chatAnchorBar = document.getElementById('chatAnchorBar');
const chatAnchorText = document.getElementById('chatAnchorText');
const btnRemoveAnchor = document.getElementById('btnRemoveAnchor');
const chatForm = document.getElementById('chatForm');
const chatInput = document.getElementById('chatInput');

const btnScan = document.getElementById('btnScan');
const scanStatus = document.getElementById('scanStatus');

// --- Helper Functions ---

/**
 * Escape HTML special characters. MUST be applied to every piece of dynamic
 * data that ends up in innerHTML: titles/summaries come from external sources
 * (HN, RSS, GitHub, DuckDuckGo) and can contain markup.
 */
function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

/**
 * Get first line of a string and truncate it.
 */
function getFirstLineTruncated(text, maxLen = 80) {
  if (!text) return '';
  const firstLine = text.split('\n')[0] || '';
  if (firstLine.length <= maxLen) return firstLine;
  return firstLine.substring(0, maxLen) + '...';
}

/**
 * Truncate a text to a specific length.
 */
function truncateText(text, maxLength = 200) {
  if (!text) return '';
  if (text.length <= maxLength) return text;
  return text.substring(0, maxLength) + '...';
}

/**
 * Format ISO datetime string to a human-readable local time or compact datetime.
 */
function formatTime(isoString) {
  if (!isoString) return '--:--';
  const date = new Date(isoString);
  return date.toLocaleTimeString(navigator.language, { hour: '2-digit', minute: '2-digit' });
}

function formatDate(isoString) {
  if (!isoString) return '--/--/----';
  const date = new Date(isoString);
  return date.toLocaleDateString(navigator.language, { day: '2-digit', month: '2-digit' }) + ' ' + 
         date.toLocaleTimeString(navigator.language, { hour: '2-digit', minute: '2-digit' });
}

/**
 * Get CSS classes and label details for sources.
 */
function getSourceDetails(sourceStr) {
  if (sourceStr === 'hackernews') {
    return { class: 'hn', label: 'HackerNews' };
  } else if (sourceStr === 'github_trending') {
    return { class: 'github', label: 'GitHub' };
  } else if (sourceStr.startsWith('rss:')) {
    const feedName = sourceStr.substring(4);
    return { class: 'rss', label: `RSS: ${feedName}` };
  } else if (sourceStr === 'youtube') {
    return { class: 'youtube', label: 'YouTube' };
  } else if (sourceStr === 'web_search') {
    return { class: 'web', label: 'Web Search' };
  }
  return { class: 'web', label: sourceStr };
}

/**
 * Get CSS class for relevance badge based on score.
 */
function getRelevanceClass(score) {
  if (score >= 8) return 'high';
  if (score >= 6) return 'medium';
  return 'low';
}

/**
 * Calculate relative times (e.g. "10m ago", "2h ago")
 */
function getRelativeTimeString(isoString) {
  const diffMs = Date.now() - new Date(isoString).getTime();
  const diffMins = Math.floor(diffMs / 60000);
  const diffHours = Math.floor(diffMins / 60);
  
  if (diffMins < 60) {
    return `${diffMins}m ago`;
  } else if (diffHours < 24) {
    return `${diffHours}h ago`;
  } else {
    const days = Math.floor(diffHours / 24);
    return `${days}d ago`;
  }
}

/**
 * Format raw relevance reason tags (like "braian:ai agent,agentic")
 * to a clean, human-readable description.
 */
function formatRelevanceReason(reasonStr) {
  const parts = reasonStr.split(':');
  if (parts.length < 2) return reasonStr;
  
  const project = parts[0];
  const hits = parts[1].split(',').map(h => h.trim()).join(', ');
  
  let projectName = project;
  if (project === 'braian') projectName = 'BRAIAN';
  else if (project === 'incentio') projectName = 'Incentio';
  else if (project === 'polypulse') projectName = 'PolyPulse';
  else if (project === 'gtm') projectName = 'GTM';
  else if (project === 'infra_comune') projectName = 'Infrastruttura Comune';
  else if (project === 'hardware_ai') projectName = 'Hardware AI';
  else if (project === 'content_ai_tools') projectName = 'Tool AI Content';
  else if (project === 'ai_models') projectName = 'Modelli AI';
  
  return `Rilevante per ${projectName}: ${hits}`;
}

// --- Main Procedures ---

/**
 * Fetch and update dashboard aggregate stats.
 */
async function loadStats() {
  const stats = await getStats();
  
  if (stats.last_cycle_at) {
    lastRunInfo.textContent = `ULTIMO GIRO: ${formatDate(stats.last_cycle_at)}`;
  } else {
    lastRunInfo.textContent = 'ULTIMO GIRO: N/A';
  }
  
  statTotal.textContent = stats.items_24h ?? 0;
  statHn.textContent = stats.by_source?.hackernews ?? 0;
  statGithub.textContent = stats.by_source?.github_trending ?? 0;
  statRss.textContent = stats.by_source?.rss ?? 0;
  statYoutube.textContent = stats.by_source?.youtube ?? 0;
  statWeb.textContent = stats.by_source?.web_search ?? 0;
  
  return stats;
}

/**
 * Fetch and render the feed based on active filters.
 */
async function loadFeed() {
  feedContainer.innerHTML = '<div style="color: var(--text-muted); font-family: var(--font-serif); font-style: italic; text-align: center; padding: 40px 0;">Caricamento feed...</div>';
  
  const filters = {
    hours: parseInt(filterHours.value),
    minScore: parseInt(filterScore.value),
    source: filterSource.value,
    includeExcluded: filterExcluded.checked
  };

  try {
    currentFeedItems = await getFeed(filters);
    renderFeed();
  } catch (error) {
    console.error('Error loading feed:', error);
    feedContainer.innerHTML = `
      <div style="color: var(--text-muted); font-family: var(--font-serif); font-style: italic; text-align: center; padding: 60px 0; border: 1px dashed var(--border-color);">
        Impossibile caricare il feed: il backend non risponde. Verifica che il server sia attivo e ricarica la pagina.
      </div>
    `;
  }
}

/**
 * Render standard feed cards.
 */
function renderFeed() {
  if (currentFeedItems.length === 0) {
    feedContainer.innerHTML = `
      <div style="color: var(--text-muted); font-family: var(--font-serif); font-style: italic; text-align: center; padding: 60px 0; border: 1px dashed var(--border-color);">
        Nessun articolo soddisfa i criteri di filtro selezionati.
      </div>
    `;
    return;
  }

  feedContainer.innerHTML = '';
  
  currentFeedItems.forEach(item => {
    const sourceDetails = getSourceDetails(item.source);
    const relevanceClass = getRelevanceClass(item.relevance_score);
    const timeLabel = getRelativeTimeString(item.collected_at);
    
    let statusBadgeHtml = '';
    let itemSubtitleHtml = '';
    
    if (item.deep_status === 'done') {
      statusBadgeHtml = `<span class="badge badge-done">Letto</span>`;
    } else if (item.deep_status === 'pending') {
      statusBadgeHtml = `<span class="badge badge-queue">In coda</span>`;
    } else if (item.deep_status === 'unavailable' && item.deep_transient === true) {
      statusBadgeHtml = `<span class="badge badge-queue">In coda (ritento)</span>`;
    } else if (item.deep_status === 'unavailable' && item.deep_transient === false) {
      const escapedReason = escapeHtml(truncateText(item.deep_reason, 200));
      const truncatedSubtitle = escapeHtml(getFirstLineTruncated(item.deep_reason, 80));
      statusBadgeHtml = `<span class="badge badge-unavailable" title="${escapedReason}">Non leggibile</span>`;
      itemSubtitleHtml = `<div class="item-subtitle">${truncatedSubtitle}</div>`;
    } else if (item.deep_status === 'excluded') {
      const escapedReason = escapeHtml(truncateText(item.deep_reason, 200));
      statusBadgeHtml = `<span class="badge badge-excluded" title="${escapedReason}">Escluso</span>`;
    }
    
    const card = document.createElement('div');
    card.className = `feed-item ${selectedItemId === item.id ? 'active' : ''}`;
    card.setAttribute('data-id', item.id);
    
    card.innerHTML = `
      <div class="item-meta">
        <span class="badge badge-source ${sourceDetails.class}">${escapeHtml(sourceDetails.label)}</span>
        <span class="badge badge-relevance ${relevanceClass}">SCORE ${escapeHtml(item.relevance_score)}</span>
        ${statusBadgeHtml}
        <span class="item-time mono-text">${escapeHtml(timeLabel)}</span>
      </div>
      <h3 class="item-title">${escapeHtml(item.title)}</h3>
      ${itemSubtitleHtml}
      <p class="item-excerpt">${escapeHtml(item.summary || 'Sommario non ancora generato — apri la card')}</p>
    `;
    
    card.addEventListener('click', () => selectItem(item.id));
    feedContainer.appendChild(card);
  });
}

/**
 * Load and display item detail.
 */
async function selectItem(itemId) {
  selectedItemId = itemId;
  
  // Highlight card in UI
  document.querySelectorAll('.feed-item').forEach(card => {
    if (card.getAttribute('data-id') === itemId) {
      card.classList.add('active');
    } else {
      card.classList.remove('active');
    }
  });

  // Display detail pane
  detailEmpty.style.display = 'none';
  detailView.style.display = 'flex';
  
  // Reset fields to load status
  detailTitle.textContent = 'Caricamento...';
  detailSummary.textContent = 'Recupero dettagli...';
  detailReasons.innerHTML = '';
  detailLink.removeAttribute('href');
  
  try {
    const item = await getItemDetails(itemId);
    
    const sourceDetails = getSourceDetails(item.source);
    const relevanceClass = getRelevanceClass(item.relevance_score);
    
    // Update badges
    detailSource.className = `badge badge-source ${sourceDetails.class}`;
    detailSource.textContent = sourceDetails.label;
    
    detailRelevance.className = `badge badge-relevance ${relevanceClass}`;
    detailRelevance.textContent = `Score ${item.relevance_score}`;
    
    detailTime.textContent = `COLLECTED: ${formatDate(item.collected_at)}`;
    detailTitle.textContent = item.title;
    detailSummary.textContent = item.summary || 'Nessun sommario disponibile per questo elemento.';
    
    // Relevance reasons list
    detailReasons.innerHTML = '';
    if (item.relevance_reasons && item.relevance_reasons.length > 0) {
      item.relevance_reasons.forEach(reason => {
        const li = document.createElement('li');
        li.textContent = formatRelevanceReason(reason);
        detailReasons.appendChild(li);
      });
    } else {
      const li = document.createElement('li');
      li.textContent = 'Nessuna motivazione specifica memorizzata.';
      detailReasons.appendChild(li);
    }
    
    // Original link
    detailLink.href = item.url || '#';
    
    if (window.innerWidth <= 768) {
      detailPanel.scrollIntoView({ behavior: 'smooth' });
    }
    
  } catch (error) {
    console.error('Error loading item detail:', error);
    detailTitle.textContent = 'Errore nel caricamento';
    detailSummary.textContent = 'Impossibile recuperare i dettagli dell\'articolo selezionato.';
  }
}

// --- Chat Subsystem ---

/**
 * Anchor the question to the currently selected item.
 */
function anchorChatToCurrentItem() {
  if (!selectedItemId) return;
  const selectedItem = currentFeedItems.find(x => x.id === selectedItemId);
  if (!selectedItem) return;
  
  anchoredItemId = selectedItemId;
  chatAnchorText.textContent = `Ancorato: "${selectedItem.title}"`;
  chatAnchorBar.style.display = 'flex';
  
  // Refocus chat input
  chatInput.focus();
}

/**
 * Remove active chat anchor.
 */
function removeChatAnchor() {
  anchoredItemId = null;
  chatAnchorBar.style.display = 'none';
}

/**
 * Append message bubble to chat box.
 */
function appendChatMessage(sender, text, sources = []) {
  const bubble = document.createElement('div');
  bubble.className = `chat-bubble ${sender}`;

  const senderName = sender === 'user' ? 'Alessio' : 'Radar AI';

  // Static skeleton only — dynamic text (user input, LLM answer, titles from
  // external sources) is set via textContent below, never via innerHTML.
  bubble.innerHTML = `
    <div class="meta"></div>
    <div class="content"></div>
  `;
  bubble.querySelector('.meta').textContent = senderName;
  bubble.querySelector('.content').textContent = text;

  if (sources && sources.length > 0) {
    const sourcesRow = document.createElement('div');
    sourcesRow.className = 'sources-row';
    sourcesRow.style.cssText = 'margin-top: 10px; border-top: 1px dashed var(--border-color); padding-top: 6px;';

    const title = document.createElement('span');
    title.className = 'sources-title';
    title.style.cssText = 'font-family: var(--font-mono); font-size: 9px; color: var(--text-muted); text-transform: uppercase; display: block; margin-bottom: 4px;';
    title.textContent = 'Fonti Citate:';
    sourcesRow.appendChild(title);

    const list = document.createElement('ul');
    list.style.cssText = 'list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 4px;';

    sources.forEach((srcId, index) => {
      const feedItem = currentFeedItems.find(item => item.id === srcId);
      const sourceName = feedItem ? feedItem.title : `Articolo [${String(srcId).substring(0, 6)}]`;
      const sourceLabel = feedItem ? getSourceDetails(feedItem.source).label : 'Web';

      const li = document.createElement('li');
      li.style.fontSize = '11px';

      const link = document.createElement('a');
      link.href = '#';
      link.className = 'chat-source-link';
      link.textContent = `[${index + 1}] ${sourceName} (${sourceLabel})`;
      link.addEventListener('click', (e) => {
        e.preventDefault();
        selectItem(srcId);
      });

      li.appendChild(link);
      list.appendChild(li);
    });

    sourcesRow.appendChild(list);
    bubble.appendChild(sourcesRow);
  }

  chatMessages.appendChild(bubble);

  // Scroll to bottom
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

/**
 * Form submit handler for chat.
 */
async function handleChatSubmit(e) {
  e.preventDefault();
  const text = chatInput.value.trim();
  if (!text) return;
  
  // Append user message
  appendChatMessage('user', text);
  chatInput.value = '';
  
  // Prepare payload details
  const activeAnchor = anchoredItemId;
  const anchoredIds = activeAnchor ? [activeAnchor] : [];
  
  // Disable form inputs during loading
  chatInput.disabled = true;
  document.getElementById('btnSubmitChat').disabled = true;
  
  // Temporary loading bubble
  const loadingBubble = document.createElement('div');
  loadingBubble.className = 'chat-bubble system';
  loadingBubble.id = 'chatLoading';
  loadingBubble.innerHTML = `<div class="meta">Radar AI</div><div class="content">Analisi in corso...</div>`;
  chatMessages.appendChild(loadingBubble);
  chatMessages.scrollTop = chatMessages.scrollHeight;

  try {
    const result = await postAsk(text, anchoredIds);
    
    // Remove loading bubble
    const loader = document.getElementById('chatLoading');
    if (loader) loader.remove();
    
    appendChatMessage('system', result.answer, result.sources);
  } catch (error) {
    console.error('Error posting question:', error);
    const loader = document.getElementById('chatLoading');
    if (loader) loader.remove();
    appendChatMessage('system', 'Si è verificato un errore durante la chiamata di analisi. Riprova più tardi.');
  } finally {
    chatInput.disabled = false;
    document.getElementById('btnSubmitChat').disabled = false;
    chatInput.focus();
  }
}

// --- Event Listeners and Init ---

let pollIntervalId = null;

function startScanPolling() {
  if (pollIntervalId) return;
  
  btnScan.disabled = true;
  scanStatus.style.display = 'inline-block';
  
  pollIntervalId = setInterval(async () => {
    try {
      const stats = await loadStats();
      if (!stats.scan_in_progress) {
        stopScanPolling();
      }
    } catch (error) {
      console.error('Error during scan polling:', error);
    }
  }, 3500); // Poll every 3.5 seconds
}

function stopScanPolling() {
  if (pollIntervalId) {
    clearInterval(pollIntervalId);
    pollIntervalId = null;
  }
  btnScan.disabled = false;
  scanStatus.style.display = 'none';
  
  // Reload feed once scanning finishes
  loadFeed();
}

async function triggerScan() {
  try {
    btnScan.disabled = true;
    scanStatus.style.display = 'inline-block';
    
    await postScanTrigger();
    startScanPolling();
  } catch (error) {
    console.error('Failed to trigger scan:', error);
    btnScan.disabled = false;
    scanStatus.style.display = 'none';
  }
}

function setupEventListeners() {
  filterSource.addEventListener('change', loadFeed);
  filterScore.addEventListener('change', loadFeed);
  filterHours.addEventListener('change', loadFeed);
  filterExcluded.addEventListener('change', loadFeed);
  
  btnAnchorAsk.addEventListener('click', anchorChatToCurrentItem);
  btnRemoveAnchor.addEventListener('click', removeChatAnchor);
  chatForm.addEventListener('submit', handleChatSubmit);
  btnScan.addEventListener('click', triggerScan);
}

async function init() {
  setupEventListeners();
  
  // Run tasks concurrently
  const [stats] = await Promise.all([
    loadStats(),
    loadFeed()
  ]);
  
  if (stats && stats.scan_in_progress) {
    startScanPolling();
  }
}

// Initialize on DOM load
document.addEventListener('DOMContentLoaded', init);
