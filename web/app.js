import { loadPyodide } from './pyodide/pyodide.mjs'

const $ = (id) => document.getElementById(id)
const dollars = (n) => `${n < 0 ? '-' : ''}$${Math.abs(Math.round(n)).toLocaleString('en-US')}`
const percent = (n) => `${(n * 100).toFixed(1)}%`
const whole = (n) => `${+(n * 100).toFixed(1)}%`
const LANGUAGE = {
  expectedInputs: [{ type: 'text', languages: ['en'] }],
  expectedOutputs: [{ type: 'text', languages: ['en'] }],
}
// Fields the visitor can correct. Percentages are shown as 25, and sent as 0.25.
const FIELDS = [
  ['price', 'Price ($)'], ['rent', 'Monthly rent ($)'], ['zip_code', 'ZIP code'],
  ['beds', 'Total bedrooms'], ['units', 'Units'], ['monthly_hoa', 'HOA per month ($)'],
  ['interest_rate', 'Interest rate (%)'], ['down_payment_pct', 'Down payment (%)'],
]
const FACT_NAMES = {
  address: 'address', zip_code: 'ZIP code', price: 'price', beds: 'bedrooms', baths: 'bathrooms',
  sqft: 'square feet', units: 'units', year_built: 'year built', monthly_hoa: 'monthly HOA',
  current_rent: 'current rent',
}
const MONEY = ['price', 'monthly_hoa', 'current_rent']

let python, prompt, saved, chromeState = 'unavailable'
const onThisComputer = ['localhost', '127.0.0.1'].includes(location.hostname)

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props)
  node.append(...children)
  return node
}

// Python errors arrive as a traceback. The last line holds the message for people.
function call(name, ...args) {
  try {
    return JSON.parse(python[name](...args))
  } catch (error) {
    const last = String(error.message).trim().split('\n').pop()
    throw new Error(last.replace(/^[\w.]*Error: /, ''))
  }
}

// ---- Readers: each takes the listing text and returns a raw JSON answer ----

const currentSample = () => saved?.samples.find((s) => s.text === $('listing').value)

const READERS = {
  saved: {
    name: 'Saved AI answer',
    about: () => currentSample()
      ? 'Gemma 4, a free open model, read this sample during testing. This is its saved answer, not a live one.'
      : 'Only for the unedited samples above.',
    ready: () => Boolean(currentSample()),
    by: 'Read by Gemma 4 (AI). This is its saved answer from testing, not a live one.',
    read: async () => JSON.stringify(currentSample().answer),
  },
  ollama: {
    name: 'Live AI on this computer',
    about: () => 'Uses the free model running in Ollama. It can take a minute.',
    ready: () => true,
    hidden: !onThisComputer,
    by: 'Read live by a free model running on this computer (AI).',
    read: async (text) => {
      const response = await fetch('api/read', { method: 'POST', body: text })
      const reply = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(reply.error ?? 'The local model isn\'t running.')
      return reply.answer
    },
  },
  chrome: {
    name: 'Live AI in Chrome',
    about: () => ({
      available: 'Uses the free model built into Chrome. Your listing stays on this computer.',
      downloadable: 'Free and private, but Chrome has to download its model first. That is several GB, once.',
      downloading: 'Chrome is still downloading its free model.',
      unavailable: 'Needs Chrome 148 or later on a computer with enough memory and disk space.',
    })[chromeState],
    ready: () => chromeState !== 'unavailable',
    by: 'Read live by the model built into Chrome (AI). Its accuracy hasn\'t been tested yet, so check the facts below.',
    read: readWithChrome,
  },
  patterns: {
    name: 'Pattern matching, no AI',
    about: () => 'Fast and works everywhere, but it takes the first number that fits. Check what it finds.',
    ready: () => true,
    by: 'Read by pattern matching (no AI). It often misreads tricky listings, so check the facts below.',
    read: async (text) => python.patterns(text),
  },
}

async function readWithChrome(text) {
  let session
  try {
    session = await LanguageModel.create({
      ...LANGUAGE,
      initialPrompts: [{ role: 'system', content: prompt.instructions }],
      monitor: (m) => m.addEventListener('downloadprogress', (event) => {
        $('download').hidden = event.loaded >= 1
        $('download').value = event.loaded
      }),
    })
    chromeState = 'available'
    return await session.prompt(text, {
      responseConstraint: prompt.schema, omitResponseConstraintInput: true,
    })
  } catch (error) {
    throw new Error(`Chrome's model couldn't read this (${error.message}). Try pattern matching instead.`)
  } finally {
    $('download').hidden = true
    session?.destroy()
  }
}

let picked = null // the visitor's own choice, kept while it's usable
function showReaders() {
  const usable = Object.keys(READERS).filter((id) => !READERS[id].hidden && READERS[id].ready())
  // Never start a multi-GB download unless someone asks for it.
  const automatic = usable.find((id) => id !== 'chrome' || chromeState === 'available')
  const chosen = usable.includes(picked) ? picked : automatic
  $('readers').querySelectorAll('label').forEach((node) => node.remove())
  for (const [id, reader] of Object.entries(READERS)) {
    if (reader.hidden) continue
    const input = el('input', {
      type: 'radio', name: 'reader', value: id, checked: id === chosen, disabled: !usable.includes(id),
    })
    input.addEventListener('change', () => { picked = id })
    $('readers').append(el('label', { className: 'reader' }, input,
      el('span', {}, el('b', { textContent: reader.name }), el('small', { textContent: reader.about() }))))
  }
}

// ---- Results ----

function number(name) {
  const text = $(name).value.replace(/[$,%\s]/g, '')
  if (text === '') return null
  const value = Number(text)
  if (!Number.isFinite(value)) throw new Error(`"${$(name).value}" isn't a number.`)
  return value
}

function evaluate() {
  try {
    const inputs = Object.fromEntries(FIELDS.map(([name]) =>
      [name, name === 'zip_code' ? $(name).value.trim() || null : number(name)]))
    for (const name of ['interest_rate', 'down_payment_pct']) {
      if (inputs[name] !== null) inputs[name] /= 100
    }
    show(call('evaluate', JSON.stringify(inputs)))
    $('status').textContent = ''
  } catch (error) {
    $('result').hidden = true
    $('status').textContent = error.message
  }
}

function show(result) {
  const { analysis, estimate, deal, rent } = result
  const flow = analysis.monthly_cash_flow
  const meaning = flow < 0
    ? `You'd pay about ${dollars(-flow)} a month to own this.`
    : `You'd keep about ${dollars(flow)} a month.`
  const breakEven = result.break_even_price === null
    ? 'No purchase price would make this rent cover the costs.'
    : `At this rent, cash flow reaches zero at a price of about ${dollars(Math.round(result.break_even_price / 1000) * 1000)}.`
  const word = { good: 'Good deal', borderline: 'Borderline', skip: 'Skip it' }[analysis.verdict]
  $('verdict').replaceChildren(
    el('strong', { className: analysis.verdict, textContent: word }),
    el('p', { textContent: `${meaning} ${breakEven}` }),
    el('ul', {}, ...analysis.reasons.map((reason) => el('li', {
      className: reason.startsWith('[yes]') ? 'yes' : 'no',
      textContent: reason.replace(/^\[\w+\]\s*/, ''),
    }))),
  )
  if (result.range && new Set([analysis.verdict, ...Object.values(result.range)]).size > 1) {
    $('verdict').append(el('p', {
      textContent: `The rent is an estimate, and it matters here: at the low end this is "${result.range.low}", at the high end "${result.range.high}".`,
    }))
  }
  drawScale(rent, analysis.break_even_rent, estimate)
  fill('numbers', [
    [estimate ? 'Monthly rent (HUD estimate)' : 'Monthly rent', dollars(rent)],
    ['Mortgage per month', dollars(analysis.monthly_mortgage)],
    ['Cash flow per month', dollars(flow)],
    ['Cash you put in', dollars(analysis.cash_invested)],
    ['Cash-on-cash return', percent(analysis.cash_on_cash)],
    ['Cap rate', percent(analysis.cap_rate)],
    ['Debt coverage', analysis.debt_coverage === null ? 'No loan' : analysis.debt_coverage.toFixed(2)],
  ])
  fill('whatif', result.what_if.map((row) => [row.name, `${dollars(row.cash_flow)}/mo`, row.verdict]))

  const notes = [...readNotes]
  if (estimate) {
    notes.push(`${estimate.notes.join(' ')} Plan for ${dollars(estimate.low)} to ${dollars(estimate.high)}. Enter your own rent if you know it.`)
  }
  if (number('monthly_hoa') === null) notes.push('The HOA fee is unknown, so this assumes there isn\'t one.')
  notes.push(`It assumes ${whole(deal.vacancy_pct)} vacancy, ${whole(deal.management_pct)} for management, ${whole(deal.maintenance_pct)} for repairs, ${whole(deal.capex_pct)} for big replacements, ${dollars(deal.annual_insurance)} a year for insurance and ${whole(deal.closing_cost_pct)} closing costs.`)
  if (deal.down_payment_pct < 0.2) notes.push('Under 20% down usually adds mortgage insurance, which isn\'t included.')
  $('notes').replaceChildren(...notes.map((text) => el('li', { textContent: text })))
  $('result').hidden = false
}

function fill(id, rows) {
  $(id).tBodies[0].replaceChildren(...rows.map(([name, ...cells]) =>
    el('tr', {}, el('th', { scope: 'row', textContent: name }), ...cells.map((c) => el('td', { textContent: c })))))
}

// One dollar scale: the rent you'd get against the rent you'd need.
function drawScale(rent, needed, estimate) {
  const low = Math.min(estimate?.low ?? rent, needed) * 0.92
  const high = Math.max(estimate?.high ?? rent, needed) * 1.08
  const at = (value) => ((value - low) / (high - low)) * 100
  const mark = (kind, value, label) => {
    const node = el('div', { className: `mark ${kind} ${at(value) > 50 ? 'right' : 'left'}`, title: label },
      el('span', { textContent: label }))
    node.style.left = `${at(value)}%`
    return node
  }
  const track = el('div', { className: 'track' })
  if (estimate) {
    const band = el('div', { className: 'band', title: `HUD range: ${dollars(estimate.low)} to ${dollars(estimate.high)}` })
    band.style.left = `${at(estimate.low)}%`
    band.style.width = `${at(estimate.high) - at(estimate.low)}%`
    track.append(band)
  }
  track.append(
    mark('rent', rent, estimate ? `HUD rent ${dollars(rent)} (${dollars(estimate.low)} to ${dollars(estimate.high)})` : `Rent ${dollars(rent)}`),
    mark('need', needed, `Break-even rent ${dollars(needed)}`),
  )
  $('scale').replaceChildren(el('figcaption', { textContent: 'Rent you\'d get and rent you\'d need' }), track)
  $('scale').hidden = false
}

let readNotes = []
const fact = (name, value) => value === null ? 'nothing'
  : MONEY.includes(name) ? dollars(value) : name === 'sqft' ? value.toLocaleString('en-US') : String(value)

// Show where reading with AI made a difference, instead of just claiming it does.
function compare(facts, text) {
  const plain = call('read', text, python.patterns(text))
  const different = Object.keys(FACT_NAMES).filter((name) => facts[name] !== plain[name])
  if (!different.length) return []
  const list = different.map((name) => `${FACT_NAMES[name]} (AI: ${fact(name, facts[name])}, patterns: ${fact(name, plain[name])})`)
  return [`Pattern matching with no AI read this differently: ${list.join('; ')}.`]
}

async function submit(event) {
  event.preventDefault()
  if (!python) return
  const text = $('listing').value
  const id = document.querySelector('[name=reader]:checked').value
  $('go').disabled = true
  $('status').textContent = 'Reading the listing…'
  try {
    const answer = await READERS[id].read(text)
    const facts = call('read', text, answer)
    readNotes = id === 'patterns' ? [] : compare(facts, text)
    if (facts.rejected.length) {
      readNotes.unshift(`Thrown out because it isn't in the listing: ${facts.rejected.map((n) => FACT_NAMES[n] ?? 'HOA fee').join(', ')}.`)
    }
    if (id === 'saved' && currentSample().note) readNotes.unshift(currentSample().note)
    if (facts.current_rent !== null) readNotes.push('The rent is what the listing says is being collected now.')
    $('read-by').textContent = READERS[id].by
    for (const [name, value] of Object.entries({ ...facts, rent: facts.current_rent })) {
      if (FIELDS.some(([field]) => field === name)) $(name).value = value === null ? '' : typeof value === 'number' ? value.toLocaleString('en-US') : value
    }
    $('facts').hidden = false
    evaluate()
    if (event.submitter && matchMedia('(max-width: 820px)').matches) $('result').scrollIntoView()
  } catch (error) {
    $('result').hidden = $('facts').hidden = true
    $('status').textContent = error.message
  } finally {
    $('go').disabled = false
    showReaders()
  }
}

// ---- Start ----

function showSamples() {
  for (const sample of saved.samples) {
    const button = el('button', { type: 'button', textContent: sample.label })
    button.addEventListener('click', () => {
      $('listing').value = sample.text
      $('listing').dispatchEvent(new Event('input'))
    })
    $('samples').append(button)
  }
}

for (const [name, label] of FIELDS) {
  const input = el('input', { id: name, type: 'text', inputMode: 'decimal', autocomplete: 'off' })
  input.addEventListener('input', evaluate)
  $('fields').append(el('label', {}, label, input))
}
$('interest_rate').value = '7.21'
$('down_payment_pct').value = '25'
$('rent').placeholder = 'HUD estimate'
$('monthly_hoa').placeholder = $('units').placeholder = 'Not stated'
$('listing-form').addEventListener('submit', submit)
$('listing').addEventListener('input', () => {
  picked = null
  showReaders()
  for (const button of $('samples').querySelectorAll('button')) {
    button.ariaPressed = String(button.textContent === currentSample()?.label)
  }
})

// Some networks answer a first download with a page of their own, which breaks
// Python in a confusing way. So check that it's really a zip, and try again if not.
async function getZip(url) {
  for (let attempt = 1; attempt <= 4; attempt++) {
    if (attempt > 1) await new Promise((resolve) => setTimeout(resolve, attempt * 500))
    try {
      const response = await fetch(url, { cache: attempt > 1 ? 'reload' : 'default' })
      const data = await response.arrayBuffer()
      const [p, k] = new Uint8Array(data)
      if (response.ok && p === 0x50 && k === 0x4b) return data
      console.warn(`${url}: attempt ${attempt} didn't return a zip file (${response.status})`)
    } catch (error) {
      console.warn(`${url}: attempt ${attempt} failed`, error)
    }
  }
  throw new Error(`Couldn't download ${url}`)
}

async function startPython() {
  const [library, bundle] = await Promise.all([getZip('pyodide/python_stdlib.zip'), getZip('analyzer.zip')])
  const stdLibURL = URL.createObjectURL(new Blob([library]))
  const runtime = await loadPyodide({ indexURL: new URL('pyodide/', location.href).href, stdLibURL })
  URL.revokeObjectURL(stdLibURL)
  runtime.unpackArchive(bundle, 'zip', { extractDir: '/app' })
  runtime.runPython(`
import sys
sys.path[:0] = ["/app/src", "/app/evals"]
from deal_analyzer import page
from run import baseline
`)
  const page = runtime.globals.get('page')
  const baseline = runtime.globals.get('baseline')
  python = {
    read: page.read, evaluate: page.evaluate,
    patterns: (text) => baseline('', text, null),
  }
  prompt = JSON.parse(page.prompt())
}

async function checkChrome() {
  if ('LanguageModel' in self) chromeState = await LanguageModel.availability(LANGUAGE)
}

showReaders()
try {
  const [, samples] = await Promise.all([
    startPython(),
    fetch('samples.json').then((response) => response.json()),
    checkChrome().catch(() => {}),
  ])
  saved = samples
  showSamples()
  showReaders()
  $('go').textContent = 'Analyze this listing'
  $('go').disabled = false
  // Start with a result on screen, unless someone has already pasted a listing.
  if (!$('listing').value) $('samples').querySelector('button').click()
  if (currentSample()) $('listing-form').requestSubmit()
} catch (error) {
  console.error(error)
  $('go').textContent = 'Couldn\'t load'
  $('status').textContent = 'The page didn\'t finish loading. Refresh to try again.'
}
