// api.js - API client with automatic mock data fallback matching CONTRACT_API.md

import { MOCK_FEED, MOCK_STATS, mockAsk, isMockScanning, triggerMockScan } from './mockData.js';

const API_BASE = '/api';
const USE_MOCK_FALLBACK = false; // Disattivato per test end-to-end reali

// Timeout per classe di endpoint: le chiamate che passano dall'LLM
// (POST /api/ask, GET /api/feed/{id} con summary da generare) possono
// richiedere 5-90 secondi; quelle solo-DB restano rapide.
const TIMEOUT_FAST_MS = 10000;
const TIMEOUT_LLM_MS = 120000;

/**
 * Helper to perform fetch with a timeout
 */
async function fetchWithTimeout(resource, options = {}) {
  const { timeout = TIMEOUT_FAST_MS } = options;
  
  const controller = new AbortController();
  const id = setTimeout(() => controller.abort(), timeout);
  
  try {
    const response = await fetch(resource, {
      ...options,
      signal: controller.signal
    });
    clearTimeout(id);
    return response;
  } catch (error) {
    clearTimeout(id);
    throw error;
  }
}

export async function getStats() {
  try {
    const response = await fetchWithTimeout(`${API_BASE}/stats`, { method: 'GET', timeout: TIMEOUT_FAST_MS });
    if (!response.ok) {
      throw new Error(`HTTP error! status: ${response.status}`);
    }
    return await response.json();
  } catch (error) {
    if (USE_MOCK_FALLBACK) {
      console.warn(`[Founder Radar] GET /api/stats failed (${error.message}). Falling back to mock data.`);
      return {
        ...MOCK_STATS,
        scan_in_progress: isMockScanning
      };
    }
    throw error;
  }
}

export async function getFeed({ hours = 24, minScore = 0, source = null, includeExcluded = false } = {}) {
  try {
    const url = new URL(`${API_BASE}/feed`, window.location.origin);
    url.searchParams.append('hours', hours);
    url.searchParams.append('min_score', minScore);
    if (source && source !== 'all') {
      url.searchParams.append('source', source);
    }
    if (includeExcluded) {
      url.searchParams.append('include_excluded', '1');
    }

    const response = await fetchWithTimeout(url.toString(), { method: 'GET', timeout: TIMEOUT_FAST_MS });
    if (!response.ok) {
      throw new Error(`HTTP error! status: ${response.status}`);
    }
    return await response.json();
  } catch (error) {
    if (USE_MOCK_FALLBACK) {
      console.warn(`[Founder Radar] GET /api/feed failed (${error.message}). Falling back to mock data.`);
      
      // Perform local mock filtering to replicate backend logic
      let items = [...MOCK_FEED];
      
      // Sort by collected_at DESC (most recent first)
      items.sort((a, b) => new Date(b.collected_at) - new Date(a.collected_at));
      
      // Filter by hours
      const cutoff = new Date(Date.now() - hours * 60 * 60 * 1000);
      items = items.filter(item => new Date(item.collected_at) >= cutoff);
      
      // Filter by score
      items = items.filter(item => item.relevance_score >= minScore);
      
      // Filter excluded unless includeExcluded is true
      if (!includeExcluded) {
        items = items.filter(item => item.deep_status !== 'excluded');
      }
      
      // Filter by source alias
      if (source && source !== 'all') {
        const SOURCE_ALIASES = {
          hn: 'hackernews',
          github: 'github_trending',
          rss: 'rss:',
          youtube: 'youtube',
          web: 'web_search',
        };
        
        const target = SOURCE_ALIASES[source] || source;
        if (target === 'rss:') {
          items = items.filter(item => item.source.startsWith('rss:'));
        } else {
          items = items.filter(item => item.source === target);
        }
      }
      
      return items;
    }
    throw error;
  }
}

export async function postAsk(question, itemIds = []) {
  try {
    const response = await fetchWithTimeout(`${API_BASE}/ask`, {
      method: 'POST',
      timeout: TIMEOUT_LLM_MS,
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        question,
        item_ids: itemIds.length > 0 ? itemIds : undefined
      })
    });
    
    if (!response.ok) {
      throw new Error(`HTTP error! status: ${response.status}`);
    }
    return await response.json();
  } catch (error) {
    if (USE_MOCK_FALLBACK) {
      console.warn(`[Founder Radar] POST /api/ask failed (${error.message}). Falling back to mock response.`);
      return mockAsk(question, itemIds);
    }
    throw error;
  }
}

export async function getItemDetails(itemId) {
  try {
    const response = await fetchWithTimeout(`${API_BASE}/feed/${itemId}`, { method: 'GET', timeout: TIMEOUT_LLM_MS });
    if (!response.ok) {
      throw new Error(`HTTP error! status: ${response.status}`);
    }
    return await response.json();
  } catch (error) {
    if (USE_MOCK_FALLBACK) {
      console.warn(`[Founder Radar] GET /api/feed/${itemId} failed (${error.message}). Falling back to mock item detail.`);
      const item = MOCK_FEED.find(x => x.id === itemId);
      if (!item) {
        throw new Error(`Item ${itemId} not found in mock data.`);
      }
      return item;
    }
    throw error;
  }
}

export async function postScanTrigger() {
  try {
    const response = await fetchWithTimeout(`${API_BASE}/scan/trigger`, {
      method: 'POST',
      timeout: TIMEOUT_FAST_MS
    });
    if (!response.ok) {
      throw new Error(`HTTP error! status: ${response.status}`);
    }
    return await response.json();
  } catch (error) {
    if (USE_MOCK_FALLBACK) {
      console.warn(`[Founder Radar] POST /api/scan/trigger failed (${error.message}). Falling back to mock trigger.`);
      triggerMockScan();
      return { success: true, scan_in_progress: true };
    }
    throw error;
  }
}
