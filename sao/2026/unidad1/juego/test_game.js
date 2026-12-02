/**
 * Test Suite de Validación para Keep Compiling & Nobody Explodes (SAO 2026 - Unidad 1)
 */
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

const indexPath = path.join(__dirname, 'index.html');
assert(fs.existsSync(indexPath), 'No se encontró sao/2026/unidad1/juego/index.html');

const html = fs.readFileSync(indexPath, 'utf-8');
const scriptMatch = html.match(/<script>([\s\S]*?)<\/script>/);
assert(scriptMatch, 'No se encontró bloque <script> en index.html');

const stubEl = () => ({
    addEventListener: () => {},
    querySelectorAll: () => [],
    querySelector: () => stubEl(),
    classList: { add: () => {}, remove: () => {}, toggle: () => {} },
    setAttribute: () => {},
    removeAttribute: () => {},
    style: {},
    innerHTML: '',
    textContent: ''
});

const sandbox = {
    window: {},
    document: {
        getElementById: stubEl,
        querySelectorAll: () => []
    },
    setInterval: () => 1,
    clearInterval: () => {},
    Math,
    Set,
    Array,
    Number,
    String
};

vm.runInNewContext(scriptMatch[1], sandbox, { filename: 'juego-unidad1.js' });

// Verificar que los escenarios son resolubles
const seqScenarios = vm.runInContext('SEQ_SCENARIOS', sandbox);
assert(seqScenarios.length >= 3, 'Debe haber al menos 3 escenarios de secuencia');
seqScenarios.forEach(sc => {
    assert.strictEqual(sc.correctOrder.length, 4, `correctOrder debe tener 4 pasos en ${sc.id}`);
    const ids = new Set(sc.steps.map(s => s.id));
    sc.correctOrder.forEach(id => assert(ids.has(id), `Paso faltante ${id} en ${sc.id}`));
    const traps = sc.steps.filter(s => s.id.includes('trap'));
    assert.strictEqual(traps.length, 1, `Debe existir exactamente 1 trampa en ${sc.id}`);
});

const graphScenarios = vm.runInContext('GRAPH_SCENARIOS', sandbox);
assert.strictEqual(graphScenarios.length, 2, 'Deben existir 2 escenarios de grafo');
const route = graphScenarios[0];
let optCost = 0;
for (let i = 0; i < route.optimalPath.length - 1; i++) {
    const a = route.optimalPath[i], b = route.optimalPath[i + 1];
    const e = route.edges.find(ed => (ed.from === a && ed.to === b) || (ed.from === b && ed.to === a));
    assert(e, `Falta arista óptima ${a}-${b}`);
    optCost += e.cost;
}
assert.strictEqual(optCost, route.optimalCost, 'Costo óptimo inconsistente');

const codes = vm.runInContext('BOMB_CODES', sandbox);
codes.forEach(c => {
    const dig = String(c).split('');
    assert.strictEqual(new Set(dig).size, 3, `Código ${c} debe tener 3 dígitos distintos para los cables`);
});

console.log('✅ test_game.js: sintaxis, escenarios, grafo óptimo y códigos 100% válidos.');
