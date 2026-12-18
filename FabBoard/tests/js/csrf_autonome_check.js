'use strict';

// Pilote Node : execute le script CSRF commun (fabsuite_core/auth.py) avec un
// DOM et un fetch simules pour verifier la reprise apres 403 de jeton.
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const racine = path.join(__dirname, '..', '..');
const auth = fs.readFileSync(
    path.join(racine, 'fabsuite_core', 'auth.py'), 'utf8'
);
const blocScript = auth.match(
    /_CSRF_SCRIPT = Markup\(r"""<script>([\s\S]*?)<\/script>/
);
const blocFormulaire = auth.match(
    /_CSRF_FORM_SCRIPT = Markup\(r"""<script>([\s\S]*?)<\/script>/
);
if (!blocScript) throw new Error('script CSRF introuvable dans auth.py');
if (!blocFormulaire) throw new Error('script formulaire CSRF introuvable');

function reponseJson(status, data) {
    return new Response(JSON.stringify(data), {
        status,
        headers: { 'Content-Type': 'application/json' }
    });
}

function attendre() {
    return new Promise((resolve) => setTimeout(resolve, 0));
}

function chargerScript(initialToken, fetchSimule) {
    const meta = {
        content: initialToken,
        getAttribute() { return this.content; },
        setAttribute(_nom, valeur) { this.content = valeur; }
    };
    const document = {
        querySelector(sel) {
            return sel === 'meta[name="csrf-token"]' ? meta : null;
        },
        querySelectorAll() { return []; },
        addEventListener() {},
        documentElement: {}
    };
    const window = {
        MutationObserver: null,
        fetch: fetchSimule,
        location: { href: '' }
    };
    const context = {
        window,
        document,
        fetch: fetchSimule,
        Headers,
        Request,
        Response,
        URLSearchParams,
        FormData,
        Blob,
        ArrayBuffer,
        Promise,
        console
    };
    vm.createContext(context);
    vm.runInContext(blocScript[1], context);
    return { window, meta, context };
}

function enTetes(init) {
    return init && init.headers instanceof Headers
        ? init.headers
        : new Headers((init && init.headers) || {});
}

async function scenarioReprise() {
    const appels = [];
    const fetchSimule = async (url, init = {}) => {
        const methode = (init.method || 'GET').toUpperCase();
        const tok = enTetes(init).get('X-CSRF-Token');
        appels.push({ url, methode, tok });
        if (url === '/admin/csrf-token') {
            return reponseJson(200, { csrf_token: 'frais' });
        }
        if (methode === 'POST') {
            if (tok === 'ancien') {
                return reponseJson(
                    403, { error: 'Jeton CSRF manquant ou invalide' }
                );
            }
            if (tok === 'frais') return reponseJson(200, { success: true });
        }
        return reponseJson(404, {});
    };
    const env = chargerScript('ancien', fetchSimule);
    const response = await env.window.fetch('/api/widgets/x/render', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: '{}'
    });
    const statut = response.status;
    const corps = await response.json();
    const apresReprise = appels.length;

    // Une requete suivante part directement avec le jeton frais.
    const suivante = await env.window.fetch('/api/widgets/y/render', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: '{}'
    });
    return {
        statut,
        corps,
        appels: appels.slice(0, apresReprise),
        meta: env.meta.content,
        suivante: { statut: suivante.status, tok: appels[appels.length - 1].tok }
    };
}

async function scenarioConcurrent() {
    const appels = [];
    const fetchSimule = async (url, init = {}) => {
        const methode = (init.method || 'GET').toUpperCase();
        const tok = enTetes(init).get('X-CSRF-Token');
        appels.push({ url, methode, tok });
        if (url === '/admin/csrf-token') {
            await attendre();
            return reponseJson(200, { csrf_token: 'frais' });
        }
        if (tok === 'frais') return reponseJson(200, { success: true });
        return reponseJson(403, { error: 'Jeton CSRF manquant ou invalide' });
    };
    const env = chargerScript('ancien', fetchSimule);
    const options = { method: 'POST', body: '{}' };
    const resultats = await Promise.all([
        env.window.fetch('/api/widgets/a/render', options),
        env.window.fetch('/api/widgets/b/render', options),
        env.window.fetch('/api/widgets/c/render', options)
    ]);
    return {
        statuts: resultats.map((r) => r.status),
        requetesJeton: appels.filter((a) => a.url === '/admin/csrf-token').length,
        reprisesFrais: appels.filter(
            (a) => a.methode === 'POST' && a.tok === 'frais'
        ).length
    };
}

async function scenarioBoucle() {
    const appels = [];
    const fetchSimule = async (url, init = {}) => {
        const methode = (init.method || 'GET').toUpperCase();
        const tok = enTetes(init).get('X-CSRF-Token');
        appels.push({ url, methode, tok });
        if (url === '/admin/csrf-token') {
            return reponseJson(200, { csrf_token: 'frais' });
        }
        // Meme le jeton frais est refuse : un seul rejeu, puis abandon.
        return reponseJson(403, { error: 'Jeton CSRF manquant ou invalide' });
    };
    const env = chargerScript('ancien', fetchSimule);
    const response = await env.window.fetch('/api/widgets/x/render', {
        method: 'POST',
        body: '{}'
    });
    await attendre();
    return { statut: response.status, appels: appels.length };
}

async function scenarioAutresErreurs() {
    const appels = [];
    let reponseCourante = null;
    const fetchSimule = async (url, init = {}) => {
        const methode = (init.method || 'GET').toUpperCase();
        appels.push({ url, methode });
        return reponseCourante;
    };
    const env = chargerScript('ancien', fetchSimule);
    reponseCourante = reponseJson(
        403, { error: 'Confirmez votre mot de passe', unlock_url: '/admin/unlock' }
    );
    const verrou = await env.window.fetch('/api/parametres/x', {
        method: 'PUT',
        body: '{}'
    });
    await attendre();
    const hrefVerrou = env.window.location.href;
    reponseCourante = reponseJson(401, {
        error: 'Authentification administrateur requise'
    });
    const auth = await env.window.fetch('/api/slides', { method: 'POST', body: '{}' });
    return {
        statutVerrou: verrou.status,
        hrefVerrou,
        statutAuth: auth.status,
        requetesJeton: appels.filter((a) => a.url === '/admin/csrf-token').length,
        appels: appels.length
    };
}

async function scenarioCorpsNonRejouable() {
    const appels = [];
    const fetchSimule = async (url, init = {}) => {
        const methode = (init.method || 'GET').toUpperCase();
        appels.push({ url, methode });
        return reponseJson(403, { error: 'Jeton CSRF manquant ou invalide' });
    };
    const env = chargerScript('ancien', fetchSimule);
    const response = await env.window.fetch('/api/widgets/x/render', {
        method: 'POST',
        body: new ReadableStream()
    });
    await attendre();
    return { statut: response.status, appels: appels.length };
}

async function scenarioFormulaireDouble() {
    const input = { value: 'ancien' };
    const ecouteurs = {};
    const form = {
        querySelector(sel) {
            return sel === 'input[name="_csrf_token"]' ? input : null;
        },
        addEventListener(nom, fn) { ecouteurs[nom] = fn; }
    };
    let soumis = 0;
    function HTMLFormElement() {}
    HTMLFormElement.prototype.submit = function () { soumis += 1; };
    const appels = [];
    let resoudre = null;
    const fetchSimule = (url) => {
        appels.push(url);
        return new Promise((resolve) => { resoudre = resolve; });
    };
    const window = { fetch: fetchSimule };
    const document = {
        querySelectorAll(sel) { return sel === 'form' ? [form] : []; }
    };
    const context = {
        window,
        document,
        fetch: fetchSimule,
        Promise,
        HTMLFormElement,
        console,
        setTimeout,
        clearTimeout
    };
    vm.createContext(context);
    vm.runInContext(blocFormulaire[1], context);
    const event = { preventDefault() {} };
    ecouteurs.submit(event);
    ecouteurs.submit(event);
    resoudre(reponseJson(200, { csrf_token: 'frais' }));
    await attendre();
    await attendre();
    await attendre();
    return { soumis, valeur: input.value, requetes: appels.length };
}

function monterFormulaire(fetchSimule) {
    const input = { value: 'ancien' };
    const ecouteurs = {};
    const form = {
        querySelector(sel) {
            return sel === 'input[name="_csrf_token"]' ? input : null;
        },
        addEventListener(nom, fn) { ecouteurs[nom] = fn; }
    };
    let soumis = false;
    let formulaireSoumis = null;
    function HTMLFormElement() {}
    HTMLFormElement.prototype.submit = function () {
        soumis = true;
        formulaireSoumis = this;
    };
    const window = { fetch: fetchSimule };
    const document = {
        querySelectorAll(sel) { return sel === 'form' ? [form] : []; }
    };
    const context = {
        window,
        document,
        fetch: fetchSimule,
        Promise,
        HTMLFormElement,
        console,
        setTimeout,
        clearTimeout
    };
    vm.createContext(context);
    vm.runInContext(blocFormulaire[1], context);
    return {
        input,
        form,
        ecouteurs,
        etat() { return { soumis, formulaireSoumis }; }
    };
}

async function scenarioFormulaire() {
    const appels = [];
    const fetchOk = async (url, init = {}) => {
        appels.push({ url, methode: (init.method || 'GET').toUpperCase() });
        return reponseJson(200, { csrf_token: 'frais' });
    };
    const montageOk = monterFormulaire(fetchOk);
    let prevented = false;
    montageOk.ecouteurs.submit({ preventDefault() { prevented = true; } });
    await attendre();
    await attendre();
    const etatOk = montageOk.etat();
    const ok = {
        prevented,
        valeur: montageOk.input.value,
        soumis: etatOk.soumis,
        memeFormulaire: etatOk.formulaireSoumis === montageOk.form,
        appels: appels.map((a) => a.url)
    };

    // Echec reseau (nouvelle page) : le formulaire part avec son ancien jeton.
    const fetchEchec = async () => { throw new Error('reseau'); };
    const montageEchec = monterFormulaire(fetchEchec);
    let preventedEchec = false;
    montageEchec.ecouteurs.submit({
        preventDefault() { preventedEchec = true; }
    });
    await attendre();
    await attendre();
    return {
        ok,
        echec: {
            prevented: preventedEchec,
            valeur: montageEchec.input.value,
            soumis: montageEchec.etat().soumis
        }
    };
}

(async () => {
    const resultats = {
        reprise: await scenarioReprise(),
        concurrent: await scenarioConcurrent(),
        boucle: await scenarioBoucle(),
        autres: await scenarioAutresErreurs(),
        corpsNonRejouable: await scenarioCorpsNonRejouable(),
        formulaire: await scenarioFormulaire(),
        formulaireDouble: await scenarioFormulaireDouble()
    };
    console.log(JSON.stringify(resultats));
})().catch((err) => {
    console.error(err && err.stack ? err.stack : String(err));
    process.exit(1);
});
