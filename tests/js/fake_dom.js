"use strict";

/**
 * Faux DOM minimal partagé par les pilotes Node de `web/js/app.js`.
 * Les éléments sont créés à la demande par identifiant, les listes de boutons
 * et de modales sont fournies par le pilote, et les événements sont déclenchables
 * à la main.
 */
function createFakeDom({ sshButtons = [], modals = new Set() } = {}) {
  const elements = new Map();

  function makeElement(id) {
    const ecouteurs = {};
    const classes = new Set();
    const element = {
      id,
      innerHTML: "",
      className: "",
      value: "",
      disabled: false,
      selectedOptions: [],
      style: {},
      dataset: {},
      children: [],
      appendChild(enfant) {
        this.children.push(enfant);
        return enfant;
      },
      append(...enfants) {
        enfants.forEach((enfant) => this.appendChild(enfant));
      },
      attributes: {},
      setAttribute(nom, valeur) {
        this.attributes[String(nom)] = String(valeur);
      },
      getAttribute(nom) {
        return Object.prototype.hasOwnProperty.call(this.attributes, nom)
          ? this.attributes[nom]
          : null;
      },
      classList: {
        add(nom) {
          classes.add(String(nom));
        },
        remove(nom) {
          classes.delete(String(nom));
        },
        contains(nom) {
          return classes.has(String(nom));
        },
        toggle(nom, force) {
          const actif = force === undefined ? !classes.has(nom) : Boolean(force);
          if (actif) classes.add(String(nom));
          else classes.delete(String(nom));
          return actif;
        },
      },
      addEventListener(type, fonction) {
        (ecouteurs[type] = ecouteurs[type] || []).push(fonction);
      },
      removeEventListener(type, fonction) {
        ecouteurs[type] = (ecouteurs[type] || []).filter((f) => f !== fonction);
      },
      declencher(type) {
        (ecouteurs[type] || []).slice().forEach((fonction) => fonction({ type }));
        // Comme le DOM : `onclick`/`oninput` sont appeles en plus des ecouteurs.
        if (
          (type === "click" || type === "input") &&
          typeof this["on" + type] === "function"
        ) {
          this["on" + type]({ type });
        }
      },
    };
    Object.defineProperty(element, "textContent", {
      get() {
        return this._text || "";
      },
      set(value) {
        this._text = String(value);
        this.innerHTML = String(value)
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;")
          .replace(/'/g, "&#39;");
      },
    });
    return element;
  }

  function getElement(id) {
    if (!elements.has(id)) elements.set(id, makeElement(id));
    return elements.get(id);
  }

  function createElement() {
    return makeElement("");
  }

  const document = {
    getElementById: getElement,
    createElement,
    createTextNode(texte) {
      return { textContent: String(texte) };
    },
    querySelectorAll(selector) {
      if (selector === ".ssh-btn") return sshButtons;
      if (selector === ".modal.show") return Array.from(modals);
      return [];
    },
    addEventListener() {},
  };

  const windowHandlers = {};
  const window = {
    addEventListener(type, fonction) {
      windowHandlers[type] = fonction;
    },
  };

  return { document, window, windowHandlers, getElement, sshButtons };
}

module.exports = { createFakeDom };
