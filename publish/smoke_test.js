#!/usr/bin/env node
"use strict";

const assert = require("node:assert/strict");
const path = require("node:path");

// Lightweight in-memory DOM + localStorage mock for smoke testing setupUI()
class FakeElement {
  constructor(tagName) {
    this.tagName = tagName.toUpperCase();
    this.id = "";
    this.title = "";
    this.value = "";
    this.placeholder = "";
    this.innerText = "";
    this.textContent = "";
    this._innerHTML = "";
    this.style = {};
    this.dataset = {};
    this.attributes = {};
    this.children = [];
    this.parentNode = null;
    this.listeners = {};
    this._classes = new Set();
    this.classList = {
      add: (c) => this._classes.add(c),
      remove: (c) => this._classes.delete(c),
      contains: (c) => this._classes.has(c),
    };
  }

  get innerHTML() {
    return this._innerHTML;
  }

  set innerHTML(val) {
    this._innerHTML = String(val);
    if (val === "") {
      this.children = [];
    }
  }

  get lastElementChild() {
    return this.children.length ? this.children[this.children.length - 1] : null;
  }

  setAttribute(k, v) {
    this.attributes[k] = String(v);
  }

  appendChild(child) {
    if (child.parentNode) child.remove();
    child.parentNode = this;
    this.children.push(child);
    return child;
  }

  prepend(child) {
    if (child.parentNode) child.remove();
    child.parentNode = this;
    this.children.unshift(child);
    return child;
  }

  remove() {
    if (!this.parentNode) return;
    const idx = this.parentNode.children.indexOf(this);
    if (idx !== -1) this.parentNode.children.splice(idx, 1);
    this.parentNode = null;
  }

  contains(target) {
    if (target === this) return true;
    for (const c of this.children) {
      if (c.contains(target)) return true;
    }
    return false;
  }

  addEventListener(type, fn) {
    if (!this.listeners[type]) this.listeners[type] = [];
    this.listeners[type].push(fn);
  }

  querySelector(selector) {
    if (selector.startsWith("#")) {
      const id = selector.slice(1);
      return this._find((el) => el.id === id);
    }
    if (selector.startsWith(".")) {
      const cls = selector.slice(1);
      return this._find((el) => el._classes.has(cls));
    }
    return null;
  }

  _find(pred) {
    for (const c of this.children) {
      if (pred(c)) return c;
      const nested = c._find(pred);
      if (nested) return nested;
    }
    return null;
  }
}

function createFakeEnvironment() {
  const storageMap = new Map();
  const head = new FakeElement("head");
  const body = new FakeElement("body");
  const root = new FakeElement("html");
  root.appendChild(head);
  root.appendChild(body);

  global.localStorage = {
    getItem: (k) => (storageMap.has(k) ? storageMap.get(k) : null),
    setItem: (k, v) => storageMap.set(k, String(v)),
    removeItem: (k) => storageMap.delete(k),
  };

  global.document = {
    head,
    body,
    createElement: (tag) => new FakeElement(tag),
    getElementById: (id) => root.querySelector(`#${id}`),
    querySelector: (sel) => root.querySelector(sel),
    querySelectorAll: () => [],
  };

  return { storageMap, head, body };
}

function runTests() {
  const env = createFakeEnvironment();
  const bot = require(path.resolve(__dirname, "../extension/infinibot.js"));

  // 1. Symmetric combo key generation
  const k1 = bot.makeComboKey("Water", "Fire");
  const k2 = bot.makeComboKey("Fire", "Water");
  assert.equal(k1.id, k2.id, "A+B and B+A must produce the same combo key");
  assert.equal(k1.id, "Fire|||Water");
  assert.equal(k1.keyA, "Fire");
  assert.equal(k1.keyB, "Water");

  // 2. Unique unordered pair math (with self-pairs): N * (N + 1) / 2
  assert.equal(bot.calcTotalUniqueCombos(0), 0);
  assert.equal(bot.calcTotalUniqueCombos(1), 1);
  assert.equal(bot.calcTotalUniqueCombos(4), 10);
  assert.equal(bot.calcTotalUniqueCombos(100), 5050);
  assert.equal(bot.calcUntestedCombos(4, 3), 7);
  assert.equal(bot.calcUntestedCombos(4, 99), 0, "Untested must never go negative");

  // 3. Speed presets and persistence
  assert.equal(bot.getSpeedConfig("normal").clickDelayMs, 100);
  assert.equal(bot.getSpeedConfig("fast").clickDelayMs, 50);
  assert.equal(bot.getSpeedConfig("turbo").clickDelayMs, 25);
  assert.equal(bot.getSpeedConfig("careful").clickDelayMs, 200);
  assert.deepEqual(
    bot.getSpeedConfig("unknown-speed"),
    bot.SPEED_PRESETS.normal,
    "Invalid speed key should fall back to normal",
  );
  bot.saveSpeed("fast");
  assert.equal(bot.loadSavedSpeed(), "fast");
  bot.saveSpeed("bogus");
  assert.equal(bot.loadSavedSpeed(), "fast", "Invalid speed should not overwrite saved value");

  // 4. Item extraction (dataset vs textContent + First Discovery stripping)
  const elWithDataset = new FakeElement("div");
  elWithDataset.dataset = { itemEmoji: "🔥", itemText: "Fire" };
  assert.deepEqual(bot.extractItemData(elWithDataset), { emoji: "🔥", text: "Fire" });

  const elWithChildren = new FakeElement("div");
  const emojiSpan = new FakeElement("span");
  emojiSpan.classList.add("item-emoji");
  emojiSpan.textContent = "🌊";
  elWithChildren.appendChild(emojiSpan);
  elWithChildren.textContent = "🌊 Tsunami First Discovery";
  assert.deepEqual(bot.extractItemData(elWithChildren), { emoji: "🌊", text: "Tsunami" });

  // 5. Log area capping prevents unbounded DOM growth
  const logBox = new FakeElement("div");
  for (let i = 0; i < 15; i++) {
    const row = new FakeElement("div");
    row.innerText = `msg-${i}`;
    logBox.prepend(row);
  }
  bot.trimLogArea(logBox, 5);
  assert.equal(logBox.children.length, 5);
  assert.equal(logBox.children[0].innerText, "msg-14", "Newest entries should be kept");
  assert.equal(logBox.children[4].innerText, "msg-10");

  // 6. UI smoke test: mounts cleanly, deduplicates style tag, toggles play/pause, persists speed, caps logs
  const ui = bot.setupUI();
  assert.ok(global.document.getElementById("infinibot-ui"), "UI container mounted");
  assert.ok(global.document.getElementById("infinibot-overlay"), "Overlay mounted");
  assert.ok(global.document.getElementById("infinibot-styles"), "Style tag mounted");

  const playBtn = global.document.getElementById("infinibot-play-btn");
  assert.ok(playBtn, "Play button exists");
  assert.match(playBtn.textContent, /Play/);
  playBtn.onclick();
  assert.match(playBtn.textContent, /Pause/);
  assert.equal(global.document.getElementById("infinibot-overlay").style.display, "block");
  playBtn.onclick();
  assert.match(playBtn.textContent, /Play/);
  assert.equal(global.document.getElementById("infinibot-overlay").style.display, "none");

  const speedSelect = global.document.getElementById("infinibot-speed-select");
  assert.ok(speedSelect, "Speed selector exists");
  speedSelect.value = "turbo";
  speedSelect.onchange({ target: speedSelect });
  assert.equal(env.storageMap.get("infinibot_speed"), "turbo");

  // Re-mounting setupUI should not duplicate <style id="infinibot-styles">
  const ui2 = bot.setupUI();
  const styleCount = env.head.children.filter((el) => el.id === "infinibot-styles").length;
  assert.equal(styleCount, 1, "Style tag must not duplicate across setupUI calls");

  // General log capping via ui.log
  for (let i = 0; i < bot.MAX_GENERAL_LOGS + 25; i++) {
    ui2.log(`entry-${i}`);
  }
  const containerEl = global.document.getElementById("infinibot-ui");
  const logsContainer = containerEl.children[containerEl.children.length - 1];
  const logAreas = logsContainer.children.map((wrap) => wrap.children[1]);
  assert.equal(logAreas[0].children.length, bot.MAX_GENERAL_LOGS);

  console.log("All InfiniBot smoke tests passed!");
}

runTests();
