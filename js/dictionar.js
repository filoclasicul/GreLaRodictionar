function truncateFeaturedText(value, limit = 320) {
  const text = String(value ?? '').replace(/\s+/g, ' ').trim();
  const characters = Array.from(text);
  if (characters.length <= limit) return text;
  const excerpt = characters.slice(0, limit).join('');
  const lastSpace = excerpt.lastIndexOf(' ');
  return `${excerpt.slice(0, lastSpace > limit * 0.65 ? lastSpace : limit).trimEnd()}…`;
}

function decodeDictionaryText(value) {
  dictionaryTextDecoder.innerHTML = String(value ?? '');
  return dictionaryTextDecoder.textContent.replace(/<br\s*\/?>/gi, ' ').replace(/\s+/g, ' ').trim();
}

function formatHomographLemma(value) {
  const text = String(value ?? '').trim();
  const match = /^(\d+)\.\s*(\S.*)$/.exec(text);
  if (!match) return text;

  const superscriptDigits = '⁰¹²³⁴⁵⁶⁷⁸⁹';
  const marker = [...match[1]].map(digit => superscriptDigits[Number(digit)]).join('');
  return `${match[2]}${marker}`;
}

function isStandaloneDictionaryReference(definition) {
  const text = decodeDictionaryText(definition)
    .replace(/^(?:¶(?:\s*(?:\d+|[IVX]+)\.)?|[IVX]+\.|\d+\.|[a-z]\))\s*/i, '')
    .trim();
  return /^(?:v\.\s+\S+|(?:Vezi|Vide)\s+\S+(?:\s+etc\.)?)\s*[.!?]?\s*$/i.test(text);
}

function getDailyDefinition(entry) {
  return entry.defs?.map(decodeDictionaryText).find(definition =>
    definition && !isStandaloneDictionaryReference(definition)
  ) || '';
}

async function loadDictionaryCatalog() {
  if (dictionaryCatalog) return dictionaryCatalog;
  if (!dictionaryCatalogLoadPromise) {
    dictionaryCatalogLoadPromise = (async () => {
      const response = await fetch('litere/catalog.json', { cache: 'no-store' });
      if (!response.ok) throw new Error(`Catalogul dicționarelor: HTTP ${response.status}`);
      const catalog = await response.json();
      for (const language of ['lat', 'gr']) {
        if (!Array.isArray(catalog?.[language])
          || !catalog[language].length
          || catalog[language].some(letter => typeof letter !== 'string' || !/^\p{L}+$/u.test(letter))) {
          throw new TypeError(`Catalogul nu conține litere valide pentru ${language}.`);
        }
      }
      dictionaryCatalog = catalog;
      return catalog;
    })();
  }

  try {
    return await dictionaryCatalogLoadPromise;
  } catch (error) {
    dictionaryCatalogLoadPromise = null;
    throw error;
  }
}

async function chooseRandomDictionaryEntry(language, catalog) {
  const languageName = language === 'gr' ? 'Greacă Veche' : 'Latină';
  const availableLetters = [...catalog[language]];
  const startingIndex = Math.floor(Math.random() * availableLetters.length);
  const letters = [
    ...availableLetters.slice(startingIndex),
    ...availableLetters.slice(0, startingIndex)
  ];
  let entries = [];

  for (const letter of letters) {
    const target = buildDictionaryTargets(letter, language)[0];
    if (!target) continue;
    await loadDictionaryTarget(target);
    entries = Object.values(lexiconData).filter(entry =>
      entry.lang === languageName
      && getDictionaryFileLetter(entry.lemmaKey) === letter
      && !entry.redirect
      && getDailyDefinition(entry)
    );
    if (entries.length) break;
  }

  if (!entries.length) throw new Error(`Nu există intrări cu definiții complete pentru limba ${languageName}.`);

  const freshEntries = entries.filter(entry => entry.lemmaKey !== previousDailyLemmas[language]);
  const selected = randomItem(freshEntries.length ? freshEntries : entries);
  previousDailyLemmas[language] = selected.lemmaKey;
  return selected;
}

function createDailyWordCard(language, entry) {
  const card = document.createElement('article');
  card.className = 'daily-selection-card';
  card.dataset.dailyLanguage = language;
  const table = document.createElement('table');
  table.className = 'daily-selection-table';
  const caption = document.createElement('caption');
  caption.textContent = `Cuvântul ${language === 'gr' ? 'grecesc' : 'latin'} al zilei`;
  table.appendChild(caption);
  const body = document.createElement('tbody');
  const addRow = (label, value) => {
    if (!value) return;
    const row = document.createElement('tr');
    const heading = document.createElement('th');
    heading.scope = 'row';
    heading.textContent = label;
    const cell = document.createElement('td');
    cell.textContent = value;
    row.append(heading, cell);
    body.appendChild(row);
  };
  const wordRow = document.createElement('tr');
  const wordHeading = document.createElement('th');
  wordHeading.scope = 'row';
  wordHeading.textContent = 'Cuvânt';
  const wordCell = document.createElement('td');
  const wordButton = document.createElement('button');
  wordButton.className = 'daily-word-link';
  wordButton.type = 'button';
  wordButton.textContent = entry.id;
  wordButton.addEventListener('click', () => openDailyDictionaryEntry(entry.lemmaKey, language));
  wordCell.appendChild(wordButton);
  wordRow.append(wordHeading, wordCell);
  body.appendChild(wordRow);

  addRow('Definiție', truncateFeaturedText(getDailyDefinition(entry), 220));
  addRow('Etimologie', truncateFeaturedText(decodeDictionaryText(entry.etym), 180));
  table.appendChild(body);
  card.appendChild(table);
  card.appendChild(createDailyCardRefreshButton(
    `Reîmprospătează cuvântul ${language === 'gr' ? 'grecesc' : 'latin'}`,
    () => refreshDictionaryHighlight(language)
  ));
  return card;
}

function openDailyDictionaryEntry(lemma, language) {
  navigateToSitePage('dictionary');
  const input = document.getElementById('searchInput');
  input.value = lemma;
  setSearchMode(language === 'gr' ? 'greek-dir' : 'latin-dir');
  document.getElementById('autocompleteDropdown').classList.remove('active');
  updateHomeView(lemma);
  renderEntry(lemma);
}

async function refreshDictionaryHighlight(language) {
  const currentCard = dictionaryDailyCards.querySelector(`[data-daily-language="${language}"]`);
  try {
    const catalog = await loadDictionaryCatalog();
    const entry = await chooseRandomDictionaryEntry(language, catalog);
    const nextCard = createDailyWordCard(language, entry);
    if (currentCard?.isConnected) currentCard.replaceWith(nextCard);
    else dictionaryDailyCards.appendChild(nextCard);
  } catch (error) {
    console.error(`Nu s-a putut reîmprospăta cuvântul pentru ${language}.`, error);
    const title = language === 'gr' ? 'Greacă veche' : 'Latină';
    const nextCard = createDailyMessageCard(
      title,
      'Nu s-a putut încărca un cuvânt. Reîncearcă.',
      true,
      () => refreshDictionaryHighlight(language),
      language
    );
    if (currentCard?.isConnected) currentCard.replaceWith(nextCard);
    else dictionaryDailyCards.appendChild(nextCard);
  }
}

async function refreshDictionaryHighlights(force = false) {
  if (dictionaryDailyLoadPromise) return dictionaryDailyLoadPromise;
  if (dictionaryDailyLoaded && !force) return;

  dictionaryDailySection.hidden = false;
  dictionaryDailyCards.replaceChildren(
    createDailyMessageCard('Greacă veche', 'Se alege un cuvânt…', false, () => refreshDictionaryHighlight('gr'), 'gr'),
    createDailyMessageCard('Latină', 'Se alege un cuvânt…', false, () => refreshDictionaryHighlight('lat'), 'lat')
  );
  const request = (async () => {
    let results;
    try {
      const catalog = await loadDictionaryCatalog();
      results = await Promise.all(['gr', 'lat'].map(async language => {
        try {
          return { language, entry: await chooseRandomDictionaryEntry(language, catalog) };
        } catch (error) {
          console.error(`Nu s-a putut alege cuvântul zilei pentru ${language}.`, error);
          return { language, error };
        }
      }));
    } catch (error) {
      console.error('Nu s-au putut încărca selecțiile din dicționar.', error);
      results = ['gr', 'lat'].map(language => ({ language, error }));
    }

    dictionaryDailyCards.replaceChildren(...results.map(result =>
      result.entry
        ? createDailyWordCard(result.language, result.entry)
        : createDailyMessageCard(
          result.language === 'gr' ? 'Greacă veche' : 'Latină',
          'Nu s-a putut încărca un cuvânt. Reîncearcă.',
          true,
          () => refreshDictionaryHighlight(result.language),
          result.language
        )
    ));
    dictionaryDailyLoaded = results.every(result => Boolean(result.entry));
  })();
  dictionaryDailyLoadPromise = request;
  try {
    await request;
  } finally {
    if (dictionaryDailyLoadPromise === request) dictionaryDailyLoadPromise = null;
  }
}

function normalizeDictionaryWord(word) {
  return String(word)
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[’']/g, '')
    .trim()
    .toLocaleLowerCase('la');
}

function findTextDictionaryLemma(word, languageGroup) {
  const normalizedWord = normalizeDictionaryWord(word);
  const wantedLanguage = languageGroup === 'gr' ? 'Greacă Veche' : 'Latină';

  for (const lemma in lexiconData) {
    const entry = lexiconData[lemma];
    if (entry.lang !== wantedLanguage) continue;
    const normalizedLemma = normalizeDictionaryWord(lemma);
    const lemmaMatches = languageGroup === 'gr'
      ? matchesSearchText(lemma, word)
      : normalizedLemma === normalizedWord;
    if (lemmaMatches) return lemma;

    const formMatches = entry.searchForms?.some(form =>
      languageGroup === 'gr'
        ? matchesSearchText(form, word)
        : normalizeDictionaryWord(form) === normalizedWord
    );
    if (formMatches) return lemma;
  }
  return null;
}

async function openTextDictionaryWord(word, languageGroup) {
  try {
    await loadRemoteDictionary(word, languageGroup);
    let lemma = findTextDictionaryLemma(word, languageGroup);
    if (lemma) {
      const redirect = lexiconData[lemma]?.redirect?.trim();
      if (redirect) {
        const redirected = Object.prototype.hasOwnProperty.call(lexiconData, redirect)
          ? redirect
          : findTextDictionaryLemma(redirect, languageGroup);
        if (redirected) lemma = redirected;
      }
      navigateToSitePage('dictionary');
      setSearchMode(languageGroup === 'gr' ? 'greek-dir' : 'latin-dir');
      const input = document.getElementById('searchInput');
      input.value = word;
      updateHomeView(word);
      renderEntry(lemma);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } else {
      setTextsSearchStatus(`Cuvântul „${word}” nu este în dicționar.`, 'error');
    }
  } catch (error) {
    setTextsSearchStatus(`Nu s-a putut verifica „${word}” în dicționar.`, 'error');
  }
}

function loadRecentSearches() {
  try {
    const stored = localStorage.getItem(recentSearchStorageKey);
    if (!stored) return [];

    const parsed = JSON.parse(stored);
    if (!Array.isArray(parsed)) {
      throw new TypeError('Istoricul căutărilor salvat nu are formatul așteptat.');
    }

    return parsed
      .filter(item => item && typeof item.query === 'string' && item.query.trim()
        && item.query.length <= 200 && recentSearchModes.has(item.mode))
      .slice(0, 10);
  } catch (error) {
    recentSearchStorageError = error;
    console.error('Nu s-a putut încărca istoricul căutărilor.', error);
    return [];
  }
}

function saveRecentSearches() {
  try {
    localStorage.setItem(recentSearchStorageKey, JSON.stringify(recentSearches));
    recentSearchStorageError = null;
  } catch (error) {
    recentSearchStorageError = error;
    console.error('Nu s-a putut salva istoricul căutărilor.', error);
  }
}

function rememberRecentSearch(query, mode = currentMode) {
  const cleanQuery = query.trim();
  if (!cleanQuery || cleanQuery.length > 200 || !recentSearchModes.has(mode)) return;

  const normalizedQuery = cleanQuery.normalize('NFC').toLocaleLowerCase();
  recentSearches = [
    { query: cleanQuery, mode },
    ...recentSearches.filter(item =>
      item.query.normalize('NFC').toLocaleLowerCase() !== normalizedQuery || item.mode !== mode
    )
  ].slice(0, 10);

  saveRecentSearches();
  if (!document.getElementById('recentSearchDropdown').hidden) renderRecentSearches();
}

function getRecentSearchModeLabel(mode) {
  return ({
    'omnia-dir': 'Omnia',
    'greek-dir': 'Greacă veche',
    'latin-dir': 'Latină',
    'omnia-rev': 'Omnia',
    'greek-rev': 'Greacă veche',
    'latin-rev': 'Latină'
  })[mode];
}

function renderRecentSearches() {
  const list = document.getElementById('recentSearchList');
  const clearButton = document.getElementById('clearRecentSearchesBtn');
  list.replaceChildren();
  clearButton.hidden = recentSearches.length === 0;

  if (!recentSearches.length) {
    const emptyMessage = document.createElement('p');
    emptyMessage.className = 'recent-search-empty';
    emptyMessage.textContent = recentSearchStorageError
      ? 'Istoricul nu poate fi accesat pe acest dispozitiv.'
      : 'Căutările tale recente vor apărea aici.';
    list.appendChild(emptyMessage);
    return;
  }

  recentSearches.forEach(item => {
    const button = document.createElement('button');
    button.className = 'recent-search-item';
    button.type = 'button';

    const query = document.createElement('span');
    query.className = 'recent-search-query';
    query.textContent = item.query;
    const mode = document.createElement('span');
    mode.className = 'recent-search-mode';
    mode.textContent = getRecentSearchModeLabel(item.mode);
    button.append(query, mode);
    button.addEventListener('click', () => openRecentSearch(item));
    list.appendChild(button);
  });

  if (recentSearchStorageError) {
    const warning = document.createElement('p');
    warning.className = 'recent-search-empty';
    warning.textContent = 'Căutările sunt disponibile doar cât timp pagina este deschisă.';
    list.appendChild(warning);
  }
}

function toggleRecentSearches() {
  const dropdown = document.getElementById('recentSearchDropdown');
  const toggle = document.getElementById('recentSearchToggle');
  const isOpen = !dropdown.hidden;
  dropdown.hidden = isOpen;
  toggle.setAttribute('aria-expanded', String(!isOpen));
  if (!isOpen) renderRecentSearches();
}

function closeRecentSearches() {
  document.getElementById('recentSearchDropdown').hidden = true;
  document.getElementById('recentSearchToggle').setAttribute('aria-expanded', 'false');
}

function clearRecentSearches() {
  recentSearches = [];
  saveRecentSearches();
  renderRecentSearches();
}

function openRecentSearch(item) {
  showingFavoritesPage = false;
  const input = document.getElementById('searchInput');
  closeRecentSearches();
  input.value = '';
  setSearchMode(item.mode);
  input.value = item.query;

  if (item.mode.endsWith('-rev')) submitSearch();
  else submitSearch();
}

function loadFavoriteWords() {
  try {
    const stored = localStorage.getItem(favoriteStorageKey);
    if (!stored) return [];
    const parsed = JSON.parse(stored);
    if (!Array.isArray(parsed)) {
      throw new TypeError('Lista cuvintelor favorite salvată nu are formatul așteptat.');
    }
    return parsed
      .filter(item => item && typeof item.key === 'string' && typeof item.word === 'string'
        && item.word.trim() && (item.lang === 'Greacă Veche' || item.lang === 'Latină'))
      .slice(0, 500);
  } catch (error) {
    favoriteStorageError = error;
    console.error('Nu s-au putut încărca cuvintele favorite.', error);
    return [];
  }
}

function saveFavoriteWords() {
  try {
    localStorage.setItem(favoriteStorageKey, JSON.stringify(favoriteWords));
    favoriteStorageError = null;
    return true;
  } catch (error) {
    favoriteStorageError = error;
    console.error('Nu s-au putut salva cuvintele favorite.', error);
    return false;
  }
}

function isFavoriteWord(data) {
  return favoriteWords.some(item => item.key === data.lemmaKey || (
    item.lang === data.lang && item.word.normalize('NFC').toLocaleLowerCase()
      === data.id.normalize('NFC').toLocaleLowerCase()
  ));
}

function toggleFavoriteWord(lemmaKey) {
  const data = lexiconData[lemmaKey];
  if (!data) return;
  const existingIndex = favoriteWords.findIndex(item =>
    item.key === data.lemmaKey || (item.lang === data.lang
      && item.word.normalize('NFC').toLocaleLowerCase() === data.id.normalize('NFC').toLocaleLowerCase())
  );
  if (existingIndex >= 0) favoriteWords.splice(existingIndex, 1);
  else favoriteWords.unshift({ key: data.lemmaKey ?? lemmaKey, word: data.id, lang: data.lang });

  const saved = saveFavoriteWords();
  const button = document.querySelector('.entry-favorite-button');
  if (button) {
    const isFavorite = isFavoriteWord(data);
    button.textContent = isFavorite ? '★' : '☆';
    button.setAttribute('aria-pressed', String(isFavorite));
    button.setAttribute('aria-label', isFavorite ? 'Elimină din cuvintele favorite' : 'Adaugă la cuvintele favorite');
    button.title = isFavorite ? 'Elimină din favorite' : 'Adaugă la favorite';
  }
  const status = document.getElementById('favoriteStatus');
  if (status) status.textContent = saved ? '' : 'Nu s-a putut salva pe acest dispozitiv.';
  if (showingFavoritesPage) renderFavoritesPage();
}

function renderFavoritesPage() {
  const display = document.getElementById('dictionaryDisplay');
  dictionaryDailySection.hidden = true;
  display.innerHTML = `
    <section class="favorites-page" aria-labelledby="favoritesPageTitle">
      <div class="favorites-page-header">
        <h1 id="favoritesPageTitle">Cuvinte favorite</h1>
        <button class="favorites-page-back" type="button">Înapoi la dicționar</button>
      </div>
      ${favoriteStorageError ? '<p class="favorites-error" role="status">Lista nu poate fi accesată pe acest dispozitiv.</p>' : ''}
      <div class="favorites-list"></div>
    </section>
  `;
  display.querySelector('.favorites-page-back').addEventListener('click', () => {
    showingFavoritesPage = false;
    display.replaceChildren();
    const input = document.getElementById('searchInput');
    if (input.value.trim()) {
      if (currentMode.endsWith('-rev')) submitSearch();
      else handleSearchInput(input.value);
    } else {
      updateHomeView('');
    }
  });

  const list = display.querySelector('.favorites-list');
  if (!favoriteWords.length) {
    const empty = document.createElement('p');
    empty.className = 'favorite-empty';
    empty.textContent = 'Nu ai adăugat încă niciun cuvânt la favorite.';
    list.appendChild(empty);
    return;
  }

  favoriteWords.forEach(item => {
    const row = document.createElement('div');
    row.className = 'favorite-list-item';
    const openButton = document.createElement('button');
    openButton.className = 'favorite-open-button';
    openButton.type = 'button';
    openButton.textContent = item.word;
    openButton.addEventListener('click', () => openFavoriteWord(item));
    const removeButton = document.createElement('button');
    removeButton.className = 'favorite-remove-button';
    removeButton.type = 'button';
    removeButton.textContent = 'Elimină';
    removeButton.setAttribute('aria-label', `Elimină ${item.word} din favorite`);
    removeButton.addEventListener('click', () => {
      favoriteWords = favoriteWords.filter(favorite => favorite !== item);
      saveFavoriteWords();
      renderFavoritesPage();
    });
    row.append(openButton, removeButton);
    list.appendChild(row);
  });
}

function openFavoriteWord(item) {
  showingFavoritesPage = false;
  const input = document.getElementById('searchInput');
  input.value = '';
  setSearchMode(item.lang === 'Greacă Veche' ? 'greek-dir' : 'latin-dir');
  input.value = item.word;
  submitSearch();
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function cleanUniversal(str) {
  if (!str) return '';
  return str
    .replace(/^\s*\d+\.\s+/, '')
    .replace(/[¹²³⁴⁵⁶⁷⁸⁹⁰]+\s*$/, '')
    .replace(/ў/g, 'y')
    .replace(/Ў/g, 'Y')
    .replace(/æ/gi, 'ae')
    .replace(/œ/gi, 'oe')
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[āă]/gi, 'a')
    .replace(/[ēĕ]/gi, 'e')
    .replace(/[īĭ]/gi, 'i')
    .replace(/[ōŏ]/gi, 'o')
    .replace(/[ūŭ]/gi, 'u')
    .replace(/[șş]/gi, 's')
    .replace(/[țţ]/gi, 't')
    .replace(/[îâ]/gi, 'i')
    .toLowerCase()
    .trim();
}

function transliterateGreek(str) {
  const greekLetters = {
    "α": "a", "β": "b", "γ": "g", "δ": "d", "ε": "e",
    "ζ": "z", "η": "e", "θ": "th", "ι": "i", "κ": "k",
    "λ": "l", "μ": "m", "ν": "n", "ξ": "x", "ο": "o",
    "π": "p", "ρ": "r", "σ": "s", "ς": "s", "τ": "t",
    "υ": "y", "φ": "ph", "χ": "ch", "ψ": "ps", "ω": "o"
  };
  const normalized = cleanUniversal(str).replace(/ς/g, "σ");
  return Array.from(normalized, letter => greekLetters[letter] || letter).join("");
}

function greekSearchKey(str) {
  const cleanText = cleanUniversal(str);
  const containsGreek = /[\u0370-\u03ff\u1f00-\u1fff]/.test(cleanText);
  return containsGreek
    ? transliterateGreek(cleanText)
    : cleanText.replace(/kh/g, "ch").replace(/ks/g, "x");
}

function getGreekFileLettersForLatinQuery(query) {
  const cleanQuery = cleanUniversal(query);
  const digraph = /^(th|ph|ch|kh|ps|ks)/.exec(cleanQuery);
  if (digraph) {
    const greekDigraphs = { th: 'θ', ph: 'φ', ch: 'χ', kh: 'χ', ps: 'ψ', ks: 'ξ' };
    return [greekDigraphs[digraph[0]]];
  }

  const firstLetter = [...cleanQuery].find(character => /\p{L}/u.test(character));
  const greekLetters = {
    a: ['α'], b: ['β'], g: ['γ'], d: ['δ'], e: ['ε', 'η'],
    z: ['ζ'], i: ['ι'], k: ['κ'], l: ['λ'], m: ['μ'],
    n: ['ν'], x: ['ξ'], o: ['ο', 'ω'], p: ['π'], r: ['ρ'],
    s: ['σ'], t: ['τ'], u: ['υ'], y: ['υ'], f: ['φ'], w: ['ω']
  };
  return greekLetters[firstLetter] || [firstLetter || 'α'];
}

function matchesSearchText(text, query) {
  const textKey = greekSearchKey(text);
  const queryKey = greekSearchKey(query);
  if (!/[\u0370-\u03ff\u1f00-\u1fff]/.test(text)) return textKey === queryKey;
  return getGreekSearchKeyVariants(queryKey).includes(textKey);
}

function matchesSearchPrefix(text, queryKey) {
  const textKey = greekSearchKey(text);
  if (!/[\u0370-\u03ff\u1f00-\u1fff]/.test(text)) return textKey.startsWith(queryKey);
  return getGreekSearchKeyVariants(queryKey).some(variant => textKey.startsWith(variant));
}

function reverseSearchWords(text) {
  return cleanUniversal(text).match(/[\p{L}\p{N}]+/gu) || [];
}

function getReverseDefinitionMatches(definition, query) {
  const queryWords = reverseSearchWords(query);
  if (!queryWords.length) return [];

  const plainDefinition = decodeDictionaryText(definition);
  const senses = plainDefinition
    .split(/\s*(?:¶(?:\s*(?:\d+|[IVX]+)\.)?|[IVX]+\.|\d+\.|[a-z]\))\s*/u)
    .map(sense => sense.trim())
    .filter(Boolean);
  const matches = [];

  senses.forEach((sense, index) => {
    const words = reverseSearchWords(sense);
    if (words.length < queryWords.length || !queryWords.every(word => words.includes(word))) return;

    let phraseIndex = -1;
    for (let position = 0; position <= words.length - queryWords.length; position++) {
      if (queryWords.every((word, offset) => words[position + offset] === word)) {
        phraseIndex = position;
        break;
      }
    }

    matches.push({
      index,
      text: sense,
      score: (phraseIndex >= 0 ? 10000 : 5000) - index - words.length / 10000 - (phraseIndex >= 0 ? phraseIndex : 0)
    });
  });

  return matches.sort((left, right) => right.score - left.score);
}

function getGreekSearchKeyVariants(key) {
  const variants = new Set([key]);
  const alternatives = [
    value => value.replace(/y/g, 'u'),
    value => value.replace(/u/g, 'y'),
    value => value.replace(/ph/g, 'f'),
    value => value.replace(/f/g, 'ph')
  ];

  alternatives.forEach(alternative => {
    [...variants].forEach(variant => variants.add(alternative(variant)));
  });
  return [...variants];
}

function normalizeParadigmForm(text, language) {
  let normalized = String(text ?? '')
    .replace(/ў/g, 'y')
    .replace(/Ў/g, 'Y')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
  if (language === 'lat') normalized = normalized.replace(/æ/g, 'ae').replace(/œ/g, 'oe');
  if (language === 'gr') normalized = normalized.replace(/ς/g, 'σ');
  return normalized.replace(/[^a-zα-ω]/g, '');
}

async function loadParadigmIndex(language, group) {
  const cacheKey = `${language}:${group}`;
  if (!paradigmIndexCache.has(cacheKey)) {
    const folder = language === 'gr' ? 'greaca' : 'latina';
    const request = fetch(`data/paradigma/${folder}/cautare/${encodeURIComponent(group)}.json`, {
      cache: 'no-store'
    }).then(async response => {
      if (response.status === 404) return {};
      if (!response.ok) throw new Error(`Răspuns HTTP ${response.status}`);
      const index = await response.json();
      if (!index || typeof index !== 'object' || Array.isArray(index)) {
        throw new TypeError('Indexul de paradigme nu conține date valide.');
      }
      return index;
    }).catch(error => {
      paradigmIndexCache.delete(cacheKey);
      throw error;
    });
    paradigmIndexCache.set(cacheKey, request);
  }
  return paradigmIndexCache.get(cacheKey);
}

async function loadParadigmTable(lemma, language) {
  const normalizedLemma = normalizeParadigmForm(lemma.replace(/[¹²³⁴⁵⁶⁷⁸⁹⁰0-9]+$/u, ''), language);
  if (!normalizedLemma) return null;

  const letter = normalizedLemma[0];
  const cacheKey = `${language}:${letter}`;
  if (!paradigmTableCache.has(cacheKey)) {
    const folder = language === 'gr' ? 'greaca' : 'latina';
    const request = fetch(`data/paradigma/${folder}/tabele/${encodeURIComponent(letter)}.json`, {
      cache: 'no-store'
    }).then(async response => {
      if (response.status === 404) return {};
      if (!response.ok) throw new Error(`Răspuns HTTP ${response.status}`);
      const table = await response.json();
      if (!table || typeof table !== 'object' || Array.isArray(table)) {
        throw new TypeError('Fișierul paradigmei nu conține date valide.');
      }
      return table;
    }).catch(error => {
      paradigmTableCache.delete(cacheKey);
      throw error;
    });
    paradigmTableCache.set(cacheKey, request);
  }

  const table = await paradigmTableCache.get(cacheKey);
  const match = Object.entries(table).find(([candidate]) =>
    normalizeParadigmForm(candidate, language) === normalizedLemma
  );
  return match ? { lemma: match[0], paradigms: match[1] } : null;
}

async function findDictionaryEntriesForParadigm(query, language) {
  const normalizedQuery = normalizeParadigmForm(query, language);
  if (!normalizedQuery) return [];

  const group = normalizedQuery.length < 2 ? '_scurte' : normalizedQuery.slice(0, 2);
  const index = await loadParadigmIndex(language, group);
  const lemmaCandidates = Array.isArray(index[normalizedQuery])
    ? [...new Set(index[normalizedQuery].filter(candidate => typeof candidate === 'string' && candidate.trim()))]
    : [];
  if (!lemmaCandidates.length) return [];

  await Promise.allSettled(
    lemmaCandidates.map(candidate => loadRemoteDictionary(candidate, language))
  );
  const wantedLanguage = language === 'gr' ? 'Greacă Veche' : 'Latină';
  const entries = new Map();
  const baseLemma = lemma => lemma.replace(/[¹²³⁴⁵⁶⁷⁸⁹⁰0-9]+$/u, '');
  const findLemmaEntry = candidate => Object.values(lexiconData).find(entry =>
    entry.lang === wantedLanguage
    && (entry.lemmaKey === candidate || matchesSearchText(baseLemma(entry.lemmaKey), candidate))
  );

  const followRedirect = async initialEntry => {
    const visited = new Set();
    let entry = initialEntry;
    while (entry?.redirect && !visited.has(entry.lemmaKey)) {
      visited.add(entry.lemmaKey);
      const redirect = decodeDictionaryText(entry.redirect).trim();
      try {
        await loadRemoteDictionary(redirect, language);
      } catch (error) {
        console.warn(`Nu s-a putut încărca trimiterea „${redirect}”.`, error);
        break;
      }
      const target = findLemmaEntry(redirect);
      if (!target) break;
      entry = target;
    }
    return entry;
  };

  for (const candidate of lemmaCandidates) {
    for (const entry of Object.values(lexiconData)) {
      if (entry.lang !== wantedLanguage) continue;
      const isCandidate = entry.lemmaKey === candidate
        || matchesSearchText(baseLemma(entry.lemmaKey), candidate)
        || entry.searchForms?.some(form => matchesSearchText(baseLemma(form), candidate));
      if (!isCandidate) continue;

      const baseEntry = await followRedirect(entry);
      if (!baseEntry.searchForms.some(form => matchesSearchText(form, query))) {
        baseEntry.searchForms.push(String(query).trim());
      }
      entries.set(baseEntry.lemmaKey, baseEntry);
    }
  }
  return [...entries.values()];
}

async function resolveParadigmSearch(query) {
  const languages = currentMode === 'greek-dir'
    ? ['gr']
    : currentMode === 'latin-dir'
      ? ['lat']
      : ['gr', 'lat'];
  const results = await Promise.allSettled(
    languages.map(language => findDictionaryEntriesForParadigm(query, language))
  );
  results.forEach(result => {
    if (result.status === 'rejected') {
      console.warn('Nu s-a putut consulta indexul de paradigme.', result.reason);
    }
  });
  const uniqueEntries = new Map();
  results.forEach(result => {
    if (result.status !== 'fulfilled') return;
    result.value.forEach(entry => uniqueEntries.set(`${entry.lang}:${entry.lemmaKey}`, entry));
  });
  return [...uniqueEntries.values()];
}

function buildDictionaryTargets(query, languageOverride = null) {
  const raw = query.trim();
  if (!raw) return [];

  const firstLetter = [...raw].find(ch => /[\p{L}]/u.test(ch)) || raw[0] || 'a';
  const normalizedFirstLetter = String(firstLetter).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const containsGreek = /[\u0370-\u03ff\u1f00-\u1fff]/.test(raw);
  const language = languageOverride || (currentMode === 'greek-dir' || (currentMode === 'omnia-dir' && containsGreek)
    ? 'gr'
    : 'lat');
  const fileLetters = language === 'gr'
    ? containsGreek
      ? [normalizedFirstLetter === 'ς' ? 'σ' : normalizedFirstLetter]
      : getGreekFileLettersForLatinQuery(raw)
    : [normalizedFirstLetter || 'a'];

  return fileLetters.map(fileLetter => ({
    language,
    fileLetter,
    path: language === 'gr'
      ? `litere/gr/${encodeURIComponent(fileLetter)}.jsonl`
      : `litere/lat/${encodeURIComponent(fileLetter)}.json`
  }));
}

function normalizeRemoteEntry(lemma, entry, language) {
  if (!entry || typeof entry !== 'object' || Array.isArray(entry)) {
    throw new TypeError(`Intrarea „${lemma}” nu este un obiect valid.`);
  }

  const rawForms = entry.forme ?? entry.forms ?? entry.variante ?? [];
  const searchForms = Array.isArray(rawForms)
    ? rawForms.map(String)
    : String(rawForms).split(/[;,]/).map(form => form.trim()).filter(Boolean);
  const rawParadigm = entry.paradigm ?? entry.paradigma ?? [];
  const dictionaryParadigm = (Array.isArray(rawParadigm) ? rawParadigm : [rawParadigm])
    .filter(row => !Array.isArray(row) && String(row ?? '').trim())
    .map(row => String(row).trim());
  const rawDefinitions = entry.definitie ?? entry.definitie_ro ?? entry.defs ?? [];
  const definitions = (Array.isArray(rawDefinitions) ? rawDefinitions : [rawDefinitions])
    .map(String)
    .filter(Boolean);
  const escape = value => escapeHtml(String(value ?? ''));
  const normalizeRelatedWords = value => {
    const words = Array.isArray(value)
      ? value
      : typeof value === 'string'
        ? value.split(/[;,]/)
        : [];
    return [...new Set(words.map(word => String(word).trim()).filter(Boolean))];
  };

  return {
    ...entry,
    lemmaKey: lemma,
    id: escape(formatHomographLemma(entry.id ?? lemma)),
    lang: language === 'gr' ? 'Greacă Veche' : 'Latină',
    pos: escape(entry.pos ?? 'Parte de vorbire nespecificată'),
    forms: escape(Array.isArray(rawForms) ? rawForms.join(', ') : rawForms),
    indicatii: escape(entry.indicatii ?? ''),
    redirect: escape(entry.trimite_la ?? ''),
    synonyms: normalizeRelatedWords(entry.sinonime ?? entry.synonyms ?? entry.sinonim),
    antonyms: normalizeRelatedWords(entry.antonime ?? entry.antonyms ?? entry.antonim),
    searchForms,
    etym: escape(entry.etym ?? entry.etimologie ?? entry.etimologia ?? entry.etymology ?? ''),
    defs: definitions.map(escape),
    citations: Array.isArray(entry.citations) ? entry.citations.map(citation => ({
      text: escape(citation.text),
      trans: escape(citation.trans),
      author: escape(citation.author)
    })) : [],
    dictionaryParadigm: dictionaryParadigm.map(escape),
    paradigm: (Array.isArray(rawParadigm) ? rawParadigm : [])
      .filter(Array.isArray)
      .map(row => row.map(escape))
  };
}

async function loadDictionaryTarget(target, allowMissing = false) {
  if (loadedDictionaryTargets.has(target.path)) return true;

  if (!remoteDictionaryCache.has(target.path)) {
    const request = fetch(target.path, { cache: 'no-store' }).then(async response => {
      if (!response.ok) {
        const error = new Error(`Răspuns HTTP ${response.status}`);
        error.status = response.status;
        throw error;
      }
      const body = await response.text();
      try {
        if (target.path.endsWith('.jsonl')) {
          return body.split(/\r?\n/).filter(line => line.trim()).map((line, index) => {
            let entry;
            try {
              entry = JSON.parse(line);
            } catch (error) {
              throw new Error(`rândul ${index + 1} nu este JSON valid: ${error.message}`);
            }
            if (!entry || typeof entry.lema !== 'string' || !entry.lema) {
              throw new TypeError(`rândul ${index + 1} nu conține o lemă validă.`);
            }
            return [entry.lema, entry];
          });
        }
        return Object.entries(JSON.parse(body));
      } catch (error) {
        if (body.trimStart().startsWith('<')) {
          throw new Error('serverul a returnat o pagină HTML, nu fișierul JSON cerut');
        }
        throw error;
      }
    });
    remoteDictionaryCache.set(target.path, request);
  }

  try {
    const entries = await remoteDictionaryCache.get(target.path);
    if (!Array.isArray(entries)) {
      throw new TypeError('Fișierul dicționarului nu conține intrări valide.');
    }
    if (loadedDictionaryTargets.has(target.path)) return true;
    for (const [lemma, entry] of entries) {
      if (!Object.prototype.hasOwnProperty.call(lexiconData, lemma)) {
        lexiconData[lemma] = normalizeRemoteEntry(lemma, entry, target.language);
      }
    }
    loadedDictionaryTargets.add(target.path);
    remoteDictionaryCache.delete(target.path);
    return true;
  } catch (error) {
    remoteDictionaryCache.delete(target.path);
    if (allowMissing && error.status === 404) return false;
    throw new Error(`${target.path}: ${error.message}`);
  }
}

async function loadRemoteDictionary(query, languageOverride = null) {
  const targets = buildDictionaryTargets(query, languageOverride);
  if (!targets.length) return;
  const needsRefresh = targets.some(target => !loadedDictionaryTargets.has(target.path));
  await Promise.all(targets.map(target => loadDictionaryTarget(target)));
  return needsRefresh;
}

async function loadAllDictionaryData(languageOverride = null) {
  const catalog = await loadDictionaryCatalog();
  const targets = [];
  for (const language of ['gr', 'lat']) {
    if (languageOverride && language !== languageOverride) continue;
    for (const fileLetter of catalog[language]) {
      targets.push({
        language,
        fileLetter,
        path: language === 'gr'
          ? `litere/gr/${encodeURIComponent(fileLetter)}.jsonl`
          : `litere/lat/${encodeURIComponent(fileLetter)}.json`
      });
    }
  }
  await Promise.all(targets.map(target => loadDictionaryTarget(target)));
}

function getDictionaryFileLetter(lemma) {
  const firstLetter = [...lemma.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()]
    .find(character => /\p{L}/u.test(character));
  return firstLetter === 'ς' ? 'σ' : firstLetter || '';
}

function sortDictionaryEntries(entries, language) {
  const locale = language === 'gr' ? 'el' : 'la';
  return entries.sort((a, b) =>
    a.id.localeCompare(b.id, locale, { sensitivity: 'base' }) ||
    a.lemmaKey.localeCompare(b.lemmaKey, locale, { sensitivity: 'base' })
  );
}

async function findAdjacentDictionaryEntry(lemmaKey, direction) {
  const currentEntry = lexiconData[lemmaKey];
  if (!currentEntry) return null;

  const language = currentEntry.lang === 'Greacă Veche' ? 'gr' : 'lat';
  const alphabet = language === 'gr'
    ? Array.from('αβγδεζηθικλμνξοπρστυφχψω')
    : Array.from('abcdefghijklmnopqrstuvwxyz');
  const currentLetter = getDictionaryFileLetter(lemmaKey);
  const currentLetterIndex = alphabet.indexOf(currentLetter);
  if (currentLetterIndex === -1) return null;

  const entriesForLetter = letter => sortDictionaryEntries(
    Object.values(lexiconData).filter(entry =>
      entry.lang === currentEntry.lang && getDictionaryFileLetter(entry.lemmaKey) === letter
    ),
    language
  );
  const currentLetterEntries = entriesForLetter(currentLetter);
  const currentIndex = currentLetterEntries.findIndex(entry => entry.lemmaKey === lemmaKey);
  const adjacentEntry = currentLetterEntries[currentIndex + direction];
  if (adjacentEntry) return adjacentEntry;

  for (let index = currentLetterIndex + direction;
    index >= 0 && index < alphabet.length;
    index += direction) {
    const letter = alphabet[index];
    const target = buildDictionaryTargets(letter, language)[0];
    if (!target) continue;
    const loaded = await loadDictionaryTarget(target, true);
    if (!loaded) continue;

    const entries = entriesForLetter(letter);
    if (entries.length) {
      return direction > 0 ? entries[0] : entries[entries.length - 1];
    }
  }

  return null;
}

async function navigateDictionary(lemmaKey, direction, button) {
  const display = document.getElementById('dictionaryDisplay');
  const buttons = [...display.querySelectorAll('.dictionary-navigation button')];
  const errorMessage = display.querySelector('.dictionary-navigation-error');
  buttons.forEach(navigationButton => {
    navigationButton.disabled = true;
  });
  errorMessage.textContent = '';

  let reachedBoundary = false;
  try {
    const adjacentEntry = await findAdjacentDictionaryEntry(lemmaKey, direction);
    if (!adjacentEntry) {
      reachedBoundary = true;
      errorMessage.textContent = direction < 0
        ? 'Nu există un cuvânt anterior în această listă.'
        : 'Nu există un cuvânt următor în această listă.';
      return;
    }
    selectSuggestion(adjacentEntry.lemmaKey);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  } catch (error) {
    errorMessage.textContent = `Nu s-a putut încărca cuvântul următor: ${error.message}`;
  } finally {
    buttons.forEach(navigationButton => {
      if (navigationButton.isConnected) {
        navigationButton.disabled = reachedBoundary && navigationButton === button;
      }
    });
  }
}

function setSearchMode(mode) {
  const previousMode = currentMode;
  pendingGreekInput = null;
  currentMode = mode;
  const allModeButtons = ['omnia-dir', 'greek-dir', 'latin-dir', 'omnia-rev', 'greek-rev', 'latin-rev'];
  allModeButtons.forEach(m => {
    const btn = document.getElementById('btn-' + m);
    if (btn) btn.classList.toggle('active', m === mode);
  });

  const input = document.getElementById('searchInput');
  if (mode === 'greek-dir' && previousMode !== 'greek-dir') {
    greekTypingSource = input.value;
    const convertedInput = transliterateGreekInput(greekTypingSource);
    input.value = convertedInput.text;
    greekOutputToSource = convertedInput.outputToSource;
  }
  const kbdBtn = document.getElementById('kbdToggleBtn');
  const kbdPanel = document.getElementById('keyboardPanel');

  kbdPanel.classList.remove('active');
  document.getElementById('autocompleteDropdown').classList.remove('active');

  const isReverse = mode.endsWith('-rev');
  kbdBtn.hidden = isReverse;

  input.placeholder = "Tastează o literă sau un cuvânt";

  if (isReverse) {
    document.getElementById('autocompleteDropdown').classList.remove('active');
    document.getElementById('dictionaryDisplay').innerHTML = '';
  } else if (mode === 'omnia-dir') {
    document.getElementById('dictionaryDisplay').innerHTML = '';
  } else {
    handleSearchInput(input.value);
  }
  input.focus();
}

function toggleGreekKeyTable() {
  const table = document.getElementById('greekKeyTable');
  const button = document.getElementById('greekKeyTableToggle');
  table.hidden = !table.hidden;
  button.setAttribute('aria-expanded', String(!table.hidden));
}

function transliterateGreekInput(text) {
  const outputToSource = [0];
  let converted = '';

  for (const match of text.matchAll(/th|ph|ch|kh|ps|ks|[\s\S]/giu)) {
    const token = match[0];
    const sourceStart = match.index;
    const sourceEnd = sourceStart + token.length;
    let greek = greekTransliterationMap[token.toLowerCase()] || token;

    if (greek !== token && token === token.toUpperCase()) {
      greek = greek.toUpperCase();
    } else if (greek !== token && token[0] === token[0].toUpperCase()) {
      greek = greek[0].toUpperCase() + greek.slice(1);
    }

    const outputStart = converted.length;
    converted += greek;
    outputToSource[outputStart] = sourceStart;
    for (let offset = outputStart + 1; offset < converted.length; offset++) {
      outputToSource[offset] = sourceStart;
    }
    outputToSource[converted.length] = sourceEnd;
  }

  converted = converted.replace(/σ(?=[\s.,;:!?)}\]]|$)/g, 'ς');
  return { text: converted, outputToSource };
}

function synchronizeGreekTypingInput(input) {
  if (currentMode !== 'greek-dir') return;

  const currentConversion = transliterateGreekInput(greekTypingSource);
  if (currentConversion.text === input.value) return;

  const caret = input.selectionStart;
  greekTypingSource = input.value;
  const convertedInput = transliterateGreekInput(greekTypingSource);
  greekOutputToSource = convertedInput.outputToSource;
  input.value = convertedInput.text;
  if (caret !== null) {
    const nextCaret = convertedInput.outputToSource.findIndex(offset => offset >= caret);
    const position = nextCaret < 0 ? input.value.length : nextCaret;
    input.setSelectionRange(position, position);
  }
}

function getGreekTypingEdit(inputType, insertedText, selectionStart, selectionEnd, inputLength) {
  let sourceStart = greekOutputToSource[selectionStart] ?? greekTypingSource.length;
  let sourceEnd = greekOutputToSource[selectionEnd] ?? greekTypingSource.length;

  if (inputType.startsWith('insert')) {
    if (insertedText === null || insertedText === undefined) return null;
  } else if (inputType === 'deleteContentBackward' && selectionStart === selectionEnd) {
    if (selectionStart === 0) return null;
    sourceStart = greekOutputToSource[selectionStart - 1] ?? 0;
  } else if (inputType === 'deleteContentForward' && selectionStart === selectionEnd) {
    if (selectionEnd >= inputLength) return null;
    sourceEnd = greekOutputToSource[selectionEnd + 1] ?? greekTypingSource.length;
  } else if (!inputType.startsWith('delete') || selectionStart === selectionEnd) {
    return null;
  }

  const nextSource = greekTypingSource.slice(0, sourceStart)
    + (insertedText || '')
    + greekTypingSource.slice(sourceEnd);
  return {
    source: nextSource,
    caretSource: sourceStart + (insertedText || '').length
  };
}

function applyGreekTypingEdit(input, edit) {
  greekTypingSource = edit.source;
  const convertedInput = transliterateGreekInput(greekTypingSource);
  greekOutputToSource = convertedInput.outputToSource;
  input.value = convertedInput.text;
  const caretPosition = convertedInput.outputToSource.findIndex(offset => offset >= edit.caretSource);
  const nextCaret = caretPosition < 0 ? input.value.length : caretPosition;
  input.setSelectionRange(nextCaret, nextCaret);
}

function applyPendingGreekTransliterationInput(input) {
  if (!pendingGreekInput) return;
  const pendingInput = pendingGreekInput;
  pendingGreekInput = null;
  if (currentMode !== 'greek-dir') return;

  const edit = getGreekTypingEdit(
    pendingInput.inputType,
    pendingInput.insertedText,
    pendingInput.selectionStart,
    pendingInput.selectionEnd,
    pendingInput.inputLength
  );
  if (edit) applyGreekTypingEdit(input, edit);
  else synchronizeGreekTypingInput(input);
}

function handleGreekTransliterationInput(event) {
  if (currentMode !== 'greek-dir') return;

  const input = event.currentTarget;
  synchronizeGreekTypingInput(input);
  if (input.selectionStart === null || input.selectionEnd === null) return;

  const edit = {
    inputType: event.inputType,
    insertedText: event.data ?? event.dataTransfer?.getData('text/plain'),
    selectionStart: input.selectionStart,
    selectionEnd: input.selectionEnd,
    inputLength: input.value.length
  };

  if (!event.cancelable) {
    pendingGreekInput = edit;
    return;
  }

  pendingGreekInput = null;
  const typingEdit = getGreekTypingEdit(
    edit.inputType,
    edit.insertedText,
    edit.selectionStart,
    edit.selectionEnd,
    edit.inputLength
  );
  if (!typingEdit) return;

  event.preventDefault();
  applyGreekTypingEdit(input, typingEdit);
  handleSearchInput(input.value);
}

function handleSearchInput(query) {
  if (currentMode === 'greek-dir') {
    const input = document.getElementById('searchInput');
    synchronizeGreekTypingInput(input);
    query = input.value;
  }

  showingFavoritesPage = false;
  updateHomeView(query);
  document.getElementById('dictionaryDisplay')
    .querySelectorAll('.dictionary-load-error')
    .forEach(message => message.remove());
  if (currentMode.endsWith('-rev')) {
    document.getElementById('autocompleteDropdown').classList.remove('active');
    document.getElementById('dictionaryDisplay').innerHTML = '';
    return;
  }
  if (currentMode === 'omnia-dir') {
    document.getElementById('autocompleteDropdown').classList.remove('active');
    document.getElementById('dictionaryDisplay').innerHTML = '';
    return;
  }

  const requestId = ++searchRequestId;
  updateLiveSuggestions(query);
  if (!query.trim()) return;

  loadRemoteDictionary(query).then(needsRefresh => {
    if (requestId !== searchRequestId || currentMode.endsWith('-rev')) return;
    if (needsRefresh) updateLiveSuggestions(query);
  }).catch(error => {
    if (requestId !== searchRequestId || currentMode.endsWith('-rev')) return;
    const display = document.getElementById('dictionaryDisplay');
    const message = display.querySelector('.dictionary-load-error')
      || document.createElement('p');
    message.className = 'dictionary-load-error';
    message.textContent = error.message;
    if (!message.isConnected) display.appendChild(message);
  }).finally(() => {
    resolveParadigmSearch(query).then(entries => {
      if (requestId !== searchRequestId || !entries.length) return;
      document.querySelectorAll('.dictionary-load-error').forEach(message => message.remove());
      updateLiveSuggestions(query);
    });
  });
}

async function submitSearch() {
  document.getElementById('autocompleteDropdown').classList.remove('active');
  const input = document.getElementById('searchInput');
  synchronizeGreekTypingInput(input);
  const query = input.value;
  if (!query.trim()) return;

  if (currentMode.startsWith('omnia-')) {
    const display = document.getElementById('dictionaryDisplay');
    try {
      display.innerHTML = '<p class="search-loading">Se caută în dicționare…</p>';
      await Promise.all([
        loadAllDictionaryData(),
        resolveParadigmSearch(query)
      ]);
      runOmniaPrefixSearch(query);
    } catch (error) {
      const message = document.createElement('p');
      message.className = 'dictionary-load-error';
      message.textContent = error.message;
      display.replaceChildren(message);
    }
    return;
  }

  if (currentMode.endsWith('-rev')) {
    const display = document.getElementById('dictionaryDisplay');
    const language = currentMode === 'latin-rev' ? 'lat' : currentMode === 'greek-rev' ? 'gr' : null;
    try {
      display.innerHTML = '<p class="search-loading">Se caută în dicționar…</p>';
      await loadAllDictionaryData(language);
      runReverseSearch(query);
    } catch (error) {
      const message = document.createElement('p');
      message.className = 'dictionary-load-error';
      message.textContent = error.message;
      display.replaceChildren(message);
    }
    return;
  }

  try {
    let directLoadError = null;
    try {
      await loadRemoteDictionary(query);
    } catch (error) {
      directLoadError = error;
    }
    const raw = query.trim();
    let matchedLemma = null;
    for (const lemma in lexiconData) {
      const item = lexiconData[lemma];
      if (currentMode === 'greek-dir' && item.lang !== 'Greacă Veche') continue;
      if (currentMode === 'latin-dir' && item.lang !== 'Latină') continue;

      const matchesForm = item.searchForms?.some(form => matchesSearchText(form, raw));
      if (lemma === raw || matchesSearchText(lemma, raw) || matchesForm) {
        matchedLemma = lemma;
        break;
      }
    }
    if (!matchedLemma) {
      const paradigmEntries = await resolveParadigmSearch(raw);
      matchedLemma = paradigmEntries[0]?.lemmaKey ?? null;
    }
    if (matchedLemma) selectSuggestion(matchedLemma, raw);
    else if (directLoadError) throw directLoadError;
    else runDirectSearch(raw);
  } catch (error) {
    const display = document.getElementById('dictionaryDisplay');
    const message = document.createElement('p');
    message.className = 'dictionary-load-error';
    message.textContent = error.message;
    display.replaceChildren(message);
  }
}

function handleSearchKeydown(event) {
  if (event.key === 'Enter') {
    event.preventDefault();
    submitSearch();
  }
}

function updateHomeView(query) {
  document.querySelector('.search-section').classList.toggle('has-active-search', Boolean(query.trim()));
  document.querySelector('.page-layout').classList.toggle('has-active-search', Boolean(query.trim()));
  dictionaryDailySection.hidden = Boolean(query.trim()) || showingFavoritesPage;
}

function updateLiveSuggestions(query) {
  const dropdown = document.getElementById('autocompleteDropdown');
  const list = document.getElementById('dropdownList');
  const title = document.getElementById('dropdownTitle');

  if (!query || query.trim() === '') {
    dropdown.classList.remove('active');
    return;
  }

  const raw = query.trim();
  const cleanQ = greekSearchKey(raw);
  const suggestions = [];
  let matchCount = 0;
  const compareSuggestions = (left, right) =>
    left.sortKey.localeCompare(right.sortKey, 'en', { sensitivity: 'base' })
    || left.item.lemmaKey.localeCompare(right.item.lemmaKey, 'en', { sensitivity: 'base' });

  for (let lemma in lexiconData) {
    const item = lexiconData[lemma];
    if (currentMode === 'greek-dir' && item.lang !== "Greacă Veche") continue;
    if (currentMode === 'latin-dir' && item.lang !== "Latină") continue;

    const matchesLemma = matchesSearchPrefix(lemma, cleanQ);
    const matchesForm = item.searchForms?.some(form => matchesSearchPrefix(form, cleanQ));
    if (matchesLemma || matchesForm) {
      matchCount++;
      const candidate = { item, sortKey: greekSearchKey(item.id) };
      const insertAt = suggestions.findIndex(suggestion =>
        compareSuggestions(candidate, suggestion) < 0
      );
      if (insertAt === -1) {
        if (suggestions.length < 5) suggestions.push(candidate);
      } else {
        suggestions.splice(insertAt, 0, candidate);
        if (suggestions.length > 5) suggestions.pop();
      }
    }
  }

  if (matchCount > 0) {
    dropdown.classList.add('active');
    title.innerText = `Recomandări pentru „${raw}” (${matchCount})`;
    list.innerHTML = suggestions.map(({ item }) => `
      <div class="dropdown-item" role="button" tabindex="0">
        <div>
          <span class="dropdown-lemma${item.lang === 'Greacă Veche' ? ' greek-text' : ''}">${item.id}</span>
          <span class="dropdown-desc">${item.defs[0] || item.pos}</span>
        </div>
      </div>
    `).join('');
    list.querySelectorAll('.dropdown-item').forEach((element, index) => {
      element.addEventListener('click', () => {
        const item = suggestions[index].item;
        selectSuggestion(item.lemmaKey ?? item.id);
      });
      element.addEventListener('keydown', event => {
        if (event.key === 'Enter') {
          event.preventDefault();
          const item = suggestions[index].item;
          selectSuggestion(item.lemmaKey ?? item.id);
        }
      });
    });
  } else {
    dropdown.classList.remove('active');
  }
}

function selectSuggestion(lemma, searchedForm = document.getElementById('searchInput').value) {
  const input = document.getElementById('searchInput');
  const displayLemma = lexiconData[lemma]?.id ?? formatHomographLemma(lemma);
  input.value = displayLemma;
  document.getElementById('autocompleteDropdown').classList.remove('active');
  updateHomeView(displayLemma);
  renderEntry(lemma, searchedForm);
}

function handleSearch(query) {
  updateHomeView(query);
  if (currentMode.endsWith('-dir')) {
    runDirectSearch(query);
  } else {
    runReverseSearch(query);
  }
}

function italicizeLatinExamples(text) {
  const latinEnding = /\b[\p{L}]+(?:āre|ēre|īre|ō|um|us|ae|is|ibus|orum|arum|are|ere|ire|isse|ent|ant)\b/iu;
  const latinFunctionWords = /\b(?:ab|ad|ante|apud|cum|de|ex|in|inter|per|post|pro|sub|super|et|non|qui|quae|quod|ut|ne|est|sunt|esse)\b/gi;

  return text.replace(/(^|[:;=]\s*)([^,;:=]+)(?=,)/g, (match, prefix, candidate) => {
    if (/[ăâîșț]/i.test(candidate) || candidate.trim().split(/\s+/).length < 2) return match;

    const functionWordCount = (candidate.match(latinFunctionWords) || []).length;
    if (!latinEnding.test(candidate) && functionWordCount < 2) return match;

    return `${prefix}<em class="definition-example">${candidate}</em>`;
  });
}

function createDictionaryReferenceLink(word, language) {
  return `<a
    class="dictionary-reference-link"
    href="#dictionar"
    data-reference-lemma="${escapeHtmlAttribute(word)}"
    data-reference-language="${language}"
  >${escapeHtml(word)}</a>`;
}

function linkDictionaryReferences(text, defaultLanguage) {
  const referencePattern = /(\b(?:Vezi|Vide|v\.)\s+)([\p{Script=Latin}][\p{Script=Latin}\p{M}\d'’\-]*[¹²³⁴⁵⁶⁷⁸⁹⁰]?)|[\u0370-\u03ff\u1f00-\u1fff][\u0370-\u03ff\u1f00-\u1fff\u0300-\u036f-]*/giu;
  return String(text ?? '').split(/(<[^>]+>)/g).map(part => {
    if (part.startsWith('<')) return part;
    return part.replace(referencePattern, (match, prefix, referredWord) => {
      if (referredWord) {
        return `${prefix}${createDictionaryReferenceLink(referredWord, defaultLanguage)}`;
      }
      return createDictionaryReferenceLink(match, 'gr');
    });
  }).join('');
}

function formatDefinition(text, defaultLanguage) {
  const markerPattern = /(^|\s)(¶(?:\s*(?:\d+|[IVX]+)\.)?|[IVX]+\.|\d+\.|[a-z]\))(?=\s|$)/g;
  const markers = [];
  let match;

  while ((match = markerPattern.exec(text)) !== null) {
    markers.push({
      index: match.index,
      end: markerPattern.lastIndex,
      label: match[2].trim()
    });
  }

  const paragraphs = [];
  const addParagraph = (content, label = '') => {
    const cleanContent = String(content ?? '').trim();
    if (!cleanContent) return;
    const markerClass = /^¶\s*(?:\d+|[IVX]+)\./.test(label) || /^\d/.test(label)
      ? 'numbered'
      : label.startsWith('¶')
        ? 'sense'
        : /^[a-z]\)/.test(label)
          ? 'lettered'
          : 'major';
    const marker = label
      ? `<span class="definition-marker${label === '¶' ? ' definition-marker-symbol' : ''}" aria-hidden="true">${label}</span>`
      : '';
    const formattedContent = italicizeLatinExamples(cleanContent);
    paragraphs.push(
      `<p class="definition-subsection ${markerClass}">${marker}${
        defaultLanguage ? linkDictionaryReferences(formattedContent, defaultLanguage) : formattedContent
      }</p>`
    );
  };

  if (!markers.length) {
    addParagraph(text);
  } else {
    addParagraph(text.slice(0, markers[0].index));
    markers.forEach((currentMarker, index) => {
      addParagraph(
        text.slice(currentMarker.end, markers[index + 1]?.index ?? text.length),
        currentMarker.label
      );
    });
  }

  return `<div class="definition-paragraphs">${paragraphs.join('')}</div>`;
}

function getDefinitionKeywords(entry) {
  const firstDefinition = entry.defs[0] || '';
  const gloss = firstDefinition
    .split(/[;(]/, 1)[0]
    .replace(/^[\sIVX\d.¶\[\]]+/, '');
  const stopWords = new Set([
    'acesta', 'aceasta', 'acestea', 'asupra', 'care', 'către', 'din', 'este',
    'fiind', 'pentru', 'prin', 'spre', 'sau', 'sub', 'unui', 'unei'
  ]);
  return new Set(
    cleanUniversal(gloss)
      .match(/\p{L}{4,}/gu)?.filter(word => !stopWords.has(word)) || []
  );
}

function getRelatedWords(data, key) {
  const explicitWords = data[key] || [];
  if (explicitWords.length || key !== 'synonyms') return explicitWords;

  const keywords = getDefinitionKeywords(data);
  if (!keywords.size) return [];

  return Object.values(lexiconData)
    .filter(entry => entry.lemmaKey !== data.lemmaKey && entry.lang === data.lang)
    .map(entry => ({
      entry,
      overlap: [...getDefinitionKeywords(entry)].filter(word => keywords.has(word)).length
    }))
    .filter(candidate => candidate.overlap > 0)
    .sort((a, b) => b.overlap - a.overlap || a.entry.id.localeCompare(b.entry.id))
    .slice(0, 10)
    .map(candidate => candidate.entry.lemmaKey);
}

function renderRelatedWords(data) {
  const groups = [
    { key: 'synonyms', label: 'Sinonime' },
    { key: 'antonyms', label: 'Antonime' }
  ];

  return `
    <section class="related-words" aria-label="Sinonime și antonime">
      <div class="section-title">Cuvinte înrudite</div>
      <div class="related-word-groups">
        ${groups.map(({ key, label }) => {
          const words = getRelatedWords(data, key);
          const isSuggested = key === 'synonyms' && !(data[key] || []).length && words.length > 0;
          const listId = `related-${key}-${escapeHtmlAttribute(data.lemmaKey)}`;
          return `
            <div class="related-word-group">
              <button
                class="related-word-toggle"
                type="button"
                aria-expanded="false"
                aria-controls="${listId}"
                data-related-toggle
              >${label} (${words.length})</button>
              <div class="related-word-list" id="${listId}" hidden>
                ${words.length
                  ? `${isSuggested ? '<span class="related-word-empty">Sugestii după cuvinte comune în definiții:</span>' : ''}
                    ${words.map((word, index) => `
                      <a
                        class="related-word-link${index < 3 ? ' featured' : ''}"
                        href="#"
                        data-related-lemma="${escapeHtmlAttribute(word)}"
                        data-related-language="${data.lang === 'Greacă Veche' ? 'gr' : 'lat'}"
                      >${escapeHtml(lexiconData[word]?.id ?? word)}</a>
                    `).join('')}`
                  : `<span class="related-word-empty">${key === 'antonyms'
                    ? 'Nu sunt antonime asociate acestui cuvânt în dicționar.'
                    : 'Nu au fost găsite cuvinte cu definiții apropiate.'}</span>`}
              </div>
            </div>
          `;
        }).join('')}
      </div>
      <p class="related-word-error" role="status" hidden></p>
    </section>
  `;
}

async function openRelatedWord(lemma, language) {
  const display = document.getElementById('dictionaryDisplay');
  try {
    document.getElementById('autocompleteDropdown').classList.remove('active');
    document.getElementById('searchInput').value = lemma;
    updateHomeView(lemma);
    await loadRemoteDictionary(lemma, language);
    if (!lexiconData[lemma]) {
      throw new Error(`Nu a fost găsită fișa pentru „${lemma}”.`);
    }
    renderEntry(lemma);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  } catch (error) {
    const message = display.querySelector('.related-word-error');
    if (message) {
      message.textContent = error.message;
      message.hidden = false;
    }
  }
}

async function openDictionaryReference(lemma, language, link) {
  const display = document.getElementById('dictionaryDisplay');
  const status = display.querySelector('.dictionary-reference-error');
  const word = String(lemma ?? '').trim();
  if (!word) return;

  status.textContent = '';
  status.hidden = true;
  link.setAttribute('aria-busy', 'true');
  try {
    await loadRemoteDictionary(word, language);
    let matchedLemma = findTextDictionaryLemma(word, language);
    if (!matchedLemma) {
      throw new Error(`Nu există încă o fișă pentru „${word}”.`);
    }

    const visited = new Set();
    while (lexiconData[matchedLemma]?.redirect && !visited.has(matchedLemma)) {
      visited.add(matchedLemma);
      const redirect = lexiconData[matchedLemma].redirect.trim();
      await loadRemoteDictionary(redirect, language);
      const redirectedLemma = findTextDictionaryLemma(redirect, language);
      if (!redirectedLemma) break;
      matchedLemma = redirectedLemma;
    }

    const input = document.getElementById('searchInput');
    setSearchMode(language === 'gr' ? 'greek-dir' : 'latin-dir');
    input.value = matchedLemma;
    updateHomeView(matchedLemma);
    renderEntry(matchedLemma);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  } catch (error) {
    const message = error?.status === 404 || /HTTP 404/.test(String(error?.message))
      ? `Nu există încă o fișă pentru „${word}”.`
      : error?.message || `Nu s-a putut deschide fișa pentru „${word}”.`;
    status.textContent = message;
    status.hidden = false;
  } finally {
    if (link.isConnected) link.removeAttribute('aria-busy');
  }
}

function runDirectSearch(query) {
  const display = document.getElementById('dictionaryDisplay');

  if (!query || query.trim() === '') {
    display.innerHTML = '';
    return;
  }

  const raw = query.trim();

  let matchedLemma = null;
  for (let lemma in lexiconData) {
    const item = lexiconData[lemma];
    if (currentMode === 'greek-dir' && item.lang !== "Greacă Veche") continue;
    if (currentMode === 'latin-dir' && item.lang !== "Latină") continue;

    const matchesForm = item.searchForms && item.searchForms.some(form => matchesSearchText(form, raw));
    if (lemma === raw || matchesSearchText(lemma, raw) || matchesForm) {
      matchedLemma = lemma;
      break;
    }
  }

  if (matchedLemma) {
    renderEntry(matchedLemma, raw);
  } else {
    showingFavoritesPage = false;
    display.innerHTML = '';
  }
}

function runOmniaPrefixSearch(query) {
  const display = document.getElementById('dictionaryDisplay');
  const raw = query.trim();
  const prefixKey = greekSearchKey(raw);
  const reverse = currentMode === 'omnia-rev';
  const matches = Object.values(lexiconData).map(item => {
    if (!reverse) {
      const matchesPrefix = matchesSearchPrefix(item.id, prefixKey)
        || item.searchForms?.some(form => matchesSearchPrefix(form, prefixKey));
      return matchesPrefix ? { item } : null;
    }

    const matchedDefinition = item.defs.map((definition, index) => {
      const match = getReverseDefinitionMatches(definition, raw)[0];
      if (!match) return null;
      return {
        num: index + 1,
        text: truncateFeaturedText(match.text, 220),
        score: match.score
      };
    }).filter(Boolean).sort((left, right) => right.score - left.score)[0];

    return matchedDefinition ? { item, matchedDefinition } : null;
  }).filter(Boolean);

  if (!matches.length) {
    const message = document.createElement('p');
    message.className = 'favorites-empty';
    message.textContent = reverse
      ? `Nu există definiții care conțin exact „${raw}”.`
      : `Nu există cuvinte care încep cu „${raw}”.`;
    display.replaceChildren(message);
    return;
  }

  matches.sort((left, right) => (right.matchedDefinition?.score ?? 0) - (left.matchedDefinition?.score ?? 0)
    || left.item.id.localeCompare(right.item.id, 'ro', { sensitivity: 'base' }));
  display.innerHTML = `<div class="reverse-results-container">${matches.map(({ item, matchedDefinition }) => `
    <div class="reverse-item-card" data-omnia-lemma="${escapeHtmlAttribute(item.lemmaKey)}" tabindex="0" role="button">
      <div class="reverse-header">
        <div>
          <span class="reverse-lemma${item.lang === 'Greacă Veche' ? ' greek-text' : ''}">${item.id}</span>
          <span class="badge badge-lang reverse-result-lang">${item.lang}</span>
          <span class="badge badge-pos">${item.pos}</span>
        </div>
        <span class="reverse-result-open-label">Vezi fișa ➔</span>
      </div>
      ${reverse
        ? `<div class="reverse-match-text omnia-match-preview"><strong>${matchedDefinition.num}.</strong> ${escapeHtml(matchedDefinition.text)}</div>`
        : `<div class="reverse-result-forms omnia-definition-preview">${escapeHtml(truncateFeaturedText(decodeDictionaryText(item.defs[0]), 240))}</div>`}
    </div>
  `).join('')}</div>`;

  display.querySelectorAll('[data-omnia-lemma]').forEach(card => {
    const open = () => selectSuggestion(card.dataset.omniaLemma);
    card.addEventListener('click', open);
    card.addEventListener('keydown', event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        open();
      }
    });
  });
}

function runReverseSearch(query) {
  const display = document.getElementById('dictionaryDisplay');

  if (!query || query.trim().length < 2) {
    display.innerHTML = '';
    return;
  }

  const raw = query.trim();
  const matches = [];

  for (let key in lexiconData) {
    const item = lexiconData[key];
    if (currentMode === 'greek-rev' && item.lang !== "Greacă Veche") continue;
    if (currentMode === 'latin-rev' && item.lang !== "Latină") continue;

    const matchedDefs = [];
    item.defs.forEach((def, idx) => {
      const definitionMatches = getReverseDefinitionMatches(def, raw);
      if (!definitionMatches.length) return;
      matchedDefs.push({
        num: idx + 1,
        text: escapeHtml(definitionMatches[0].text),
        score: definitionMatches[0].score
      });
    });

    if (matchedDefs.length > 0) {
      matches.push({
        lemma: item.lemmaKey ?? item.id,
        displayLemma: item.id,
        lang: item.lang,
        pos: item.pos,
        forms: item.forms,
        defs: matchedDefs,
        score: Math.max(...matchedDefs.map(definition => definition.score))
      });
    }
  }

  if (matches.length === 0) {
    const message = document.createElement('p');
    message.className = 'favorites-empty';
    message.textContent = `Nu există definiții care conțin exact „${raw}”.`;
    display.replaceChildren(message);
    return;
  }

  matches.sort((left, right) => right.score - left.score
    || left.displayLemma.localeCompare(right.displayLemma, 'ro', { sensitivity: 'base' }));
  let html = `<div class="reverse-results-container">`;
  matches.forEach(m => {
    html += `
      <div class="reverse-item-card">
        <div class="reverse-header">
          <div>
            <span class="reverse-lemma">${m.displayLemma}</span>
            <span class="badge badge-lang reverse-result-lang">${m.lang}</span>
            <span class="badge badge-pos">${m.pos}</span>
          </div>
          <span class="reverse-result-open-label">Vezi fișa ➔</span>
        </div>
        <div class="reverse-result-forms"><em>${m.forms}</em></div>
        <div class="reverse-match-text">
          ${m.defs.map(d => `<div><strong>${d.num}.</strong> ${formatDefinition(d.text)}</div>`).join('')}
        </div>
      </div>
    `;
  });
  html += `</div>`;
  display.innerHTML = html;
  display.querySelectorAll('.reverse-item-card').forEach((element, index) => {
    element.addEventListener('click', () => selectSuggestion(matches[index].lemma));
  });
}

function translateParadigmText(value) {
  const text = String(value);
  const exactTranslations = {
    unattested: 'neatestat',
    'gender unattested': 'gen neatestat'
  };
  if (exactTranslations[text]) return exactTranslations[text];

  return [
    ['present active indicative of sum', 'indicativ prezent activ al verbului sum'],
    ['imperfect active indicative of sum', 'indicativ imperfect activ al verbului sum'],
    ['future active indicative of sum', 'indicativ viitor activ al verbului sum'],
    ['present active subjunctive of sum', 'conjunctiv prezent activ al verbului sum'],
    ['imperfect active subjunctive of sum', 'conjunctiv imperfect activ al verbului sum'],
    ['gender unattested', 'gen neatestat'],
    ['with movable nu', 'cu ni mobil'],
    ['m indeclinable', 'm., indeclinabil'],
    ['f indeclinable', 'f., indeclinabil'],
    ['n indeclinable', 'n., indeclinabil'],
    ['unattested', 'neatestat']
  ].reduce((result, [english, romanian]) => result.replaceAll(english, romanian), text);
}

function renderParadigmValue(value) {
  return `<span class="paradigm-form-options">${translateParadigmText(value).split(' / ').map(form =>
    `<span class="paradigm-form-option">${escapeHtml(form)}</span>`
  ).join('')}</span>`;
}

function renderParadigmTable(title, headers, rows) {
  if (!rows.length) return '';
  return `
    <div class="paradigm-subtable">
      ${title ? `<h3>${escapeHtml(title)}</h3>` : ''}
      <div class="paradigm-table-wrap">
        <table class="paradigm-table">
          <thead><tr>${headers.map(header => `<th>${escapeHtml(header)}</th>`).join('')}</tr></thead>
          <tbody>
            ${rows.map(row => `<tr>${row.map((value, index) =>
              `<td class="${index === row.length - 1 ? 'paradigm-form-value' : ''}">${value}</td>`
            ).join('')}</tr>`).join('')}
          </tbody>
        </table>
      </div>
    </div>
  `;
}

function renderStructuredParadigm(partOfSpeech, block) {
  const labels = {
    noun: 'Substantiv',
    verb: 'Verb',
    adj: 'Adjectiv',
    adv: 'Adverb',
    name: 'Nume propriu',
    pron: 'Pronume',
    prep: 'Prepoziție',
    conj: 'Conjuncție',
    interj: 'Interjecție',
    intj: 'Interjecție',
    num: 'Numeral',
    det: 'Determinant',
    article: 'Articol',
    particle: 'Particulă',
    postp: 'Postpoziție',
    prep_phrase: 'Locuțiune prepozițională',
    combining_form: 'Element de compunere',
    contraction: 'Contracție'
  };
  const basePartOfSpeech = partOfSpeech.replace(/_\d+$/u, '');
  const title = labels[basePartOfSpeech] || partOfSpeech.replaceAll('_', ' ');
  const sections = [];

  if (block._c) {
    sections.push(`<p class="paradigm-canonical-form"><span>Forma canonică</span><strong>${escapeHtml(translateParadigmText(block._c))}</strong></p>`);
  }

  if (block.moduri) {
    const rows = [];
    for (const [mood, tenses] of Object.entries(block.moduri)) {
      for (const [tense, voices] of Object.entries(tenses)) {
        for (const [voice, numbers] of Object.entries(voices)) {
          for (const [number, persons] of Object.entries(numbers)) {
            for (const [person, form] of Object.entries(persons)) {
              rows.push([
                escapeHtml(translateParadigmText(mood)),
                escapeHtml(translateParadigmText(tense)),
                escapeHtml(translateParadigmText(voice)),
                escapeHtml(translateParadigmText(person)),
                escapeHtml(translateParadigmText(number)),
                renderParadigmValue(form)
              ]);
            }
          }
        }
      }
    }
    sections.push(renderParadigmTable(
      '',
      ['Mod', 'Timp', 'Diateză', 'Persoană', 'Număr', 'Forme'],
      rows
    ));
  }

  if (block.nepersonale) {
    const rows = [];
    for (const [type, forms] of Object.entries(block.nepersonale)) {
      for (const [description, form] of Object.entries(forms)) {
        rows.push([
          escapeHtml(translateParadigmText(type)),
          escapeHtml(translateParadigmText(description)),
          renderParadigmValue(form)
        ]);
      }
    }
    sections.push(renderParadigmTable(
      'Forme nepersonale',
      ['Tip', 'Caracteristici', 'Forme'],
      rows
    ));
  }

  if (block.declinare_gen) {
    const rows = [];
    for (const [group, cases] of Object.entries(block.declinare_gen)) {
      for (const [grammaticalCase, numbers] of Object.entries(cases)) {
        for (const [number, form] of Object.entries(numbers)) {
          rows.push([
            escapeHtml(translateParadigmText(group)),
            escapeHtml(translateParadigmText(grammaticalCase)),
            escapeHtml(translateParadigmText(number)),
            renderParadigmValue(form)
          ]);
        }
      }
    }
    sections.push(renderParadigmTable(
      'Declinare',
      ['Grad / gen', 'Caz', 'Număr', 'Forme'],
      rows
    ));
  }

  if (block.declinare) {
    const rows = [];
    for (const [grammaticalCase, numbers] of Object.entries(block.declinare)) {
      for (const [number, form] of Object.entries(numbers)) {
        rows.push([
          escapeHtml(translateParadigmText(grammaticalCase)),
          escapeHtml(translateParadigmText(number)),
          renderParadigmValue(form)
        ]);
      }
    }
    sections.push(renderParadigmTable(
      'Declinare',
      ['Caz', 'Număr', 'Forme'],
      rows
    ));
  }

  if (block.alte_forme) {
    const rows = Object.entries(block.alte_forme).map(([description, form]) => [
      escapeHtml(translateParadigmText(description)),
      renderParadigmValue(form)
    ]);
    sections.push(renderParadigmTable(
      'Alte forme',
      ['Caracteristici', 'Forme'],
      rows
    ));
  }

  return `<section class="paradigm-block"><h2>${escapeHtml(title)}</h2>${sections.join('')}</section>`;
}

function renderParadigmTables(paradigm) {
  const structured = Object.entries(paradigm.paradigms).filter(([, block]) =>
    block && typeof block === 'object'
    && ['moduri', 'nepersonale', 'declinare', 'declinare_gen', 'alte_forme'].some(key => key in block)
  );
  if (structured.length) {
    return structured.map(([partOfSpeech, block]) =>
      renderStructuredParadigm(partOfSpeech, block)
    ).join('');
  }

  const labels = {
    _c: 'formă canonică',
    act: 'activ',
    pass: 'pasiv',
    mid: 'mediu',
    mp: 'mediopasiv',
    dep: 'deponent',
    pres: 'prezent',
    impf: 'imperfect',
    fut: 'viitor',
    aor: 'aorist',
    perf: 'perfect',
    plup: 'mai mult ca perfect',
    futp: 'viitor anterior',
    past: 'trecut',
    ind: 'indicativ',
    subj: 'conjunctiv',
    opt: 'optativ',
    imp: 'imperativ',
    inf: 'infinitiv',
    part: 'participiu',
    ger: 'gerunziu',
    gdv: 'gerundiv',
    sup: 'supin',
    nom: 'nominativ',
    gen: 'genitiv',
    dat: 'dativ',
    acc: 'acuzativ',
    abl: 'ablativ',
    voc: 'vocativ',
    loc: 'locativ',
    ins: 'instrumental',
    sg: 'singular',
    pl: 'plural',
    du: 'dual',
    m: 'masculin',
    f: 'feminin',
    n: 'neutru',
    pos: 'pozitiv',
    comp: 'comparativ',
    alternative: 'formă alternativă',
    'noun-from-verb': 'substantiv derivat din verb',
    obsolete: 'formă învechită',
    proscribed: 'formă nerecomandată',
    vulgar: 'formă populară',
    latin: 'latină',
    'late-latin': 'latina târzie',
    'medieval-latin': 'latina medievală',
    'old-latin': 'latina veche',
    'new-latin': 'latina nouă',
    archaic: 'arhaică',
    rare: 'rară',
    poetic: 'poetică',
    'post-classical': 'postclasică',
    historical: 'istorică',
    common: 'comună',
    medieval: 'medievală',
    late: 'târzie',
    att: 'atică',
    ion: 'ionică',
    dor: 'dorică',
    aeol: 'eolică',
    ep: 'epică',
    koi: 'koine',
    'old-attic': 'atică veche',
    arcadocypriot: 'arcadocipriotă',
    boeotian: 'beoțiană',
    corinthian: 'corintică',
    cretan: 'cretană',
    cypriot: 'cipriotă',
    elean: 'eleană',
    laconian: 'laconiană',
    lesbian: 'lesbiană',
    thessalian: 'tesaliană',
    abbreviation: 'abreviere',
    adjective: 'adjectivă',
    adverb: 'adverb',
    adverbial: 'adverbială',
    apocopic: 'apocopată',
    'before-vowel': 'înaintea unei vocale',
    conditional: 'condițional',
    contracted: 'contractată',
    'declension-1': 'declinarea I',
    diminutive: 'diminutiv',
    emphatic: 'emfatică',
    'error-unrecognized-form': 'formă nerecunoscută',
    especially: 'în special',
    'multiword-construction': 'construcție cu mai multe cuvinte',
    oblique: 'caz oblic',
    potential: 'potențial',
    prefix: 'prefix',
    pronominal: 'pronominală',
    reduplication: 'reduplicare',
    sigmatic: 'sigmatică',
    sometimes: 'uneori',
    symbol: 'simbol',
    unknown: 'necunoscută'
  };
  const partOfSpeechLabels = {
    noun: 'Substantiv',
    verb: 'Verb',
    adj: 'Adjectiv',
    adv: 'Adverb',
    name: 'Nume propriu',
    pron: 'Pronume',
    prep: 'Prepoziție',
    conj: 'Conjuncție',
    interj: 'Interjecție',
    intj: 'Interjecție',
    num: 'Numeral',
    det: 'Determinant',
    article: 'Articol',
    particle: 'Particulă',
    postp: 'Postpoziție',
    prep_phrase: 'Locuțiune prepozițională',
    combining_form: 'Element de compunere',
    contraction: 'Contracție'
  };
  const columns = [
    ['person', new Set(['1', '2', '3'])],
    ['voice', new Set(['act', 'pass', 'mid', 'mp', 'dep'])],
    ['mood', new Set(['ind', 'subj', 'opt', 'imp', 'inf', 'part', 'ger', 'gdv', 'sup', 'conditional', 'potential'])],
    ['tense', new Set(['pres', 'impf', 'fut', 'aor', 'perf', 'plup', 'futp', 'past'])],
    ['case', new Set(['nom', 'gen', 'dat', 'acc', 'abl', 'voc', 'loc', 'ins', 'oblique'])],
    ['number', new Set(['sg', 'pl', 'du'])],
    ['gender', new Set(['m', 'f', 'n', 'common'])]
  ];
  const translateTag = part => labels[part]
    || translateParadigmText(part.replaceAll('_', ' ').replaceAll('-', ' '));
  const splitParadigmKey = key => {
    const values = {
      person: '—',
      voice: '—',
      mood: '—',
      tense: '—',
      case: '—',
      number: '—',
      gender: '—',
      notes: []
    };
    key.split('.').forEach(part => {
      const column = columns.find(([, tags]) => tags.has(part));
      if (part === '_c' || part === 'alternative') {
        values.notes.push(translateTag(part));
      } else if (column) {
        const [name] = column;
        const translated = name === 'person'
          ? ({ 1: 'I', 2: 'a II-a', 3: 'a III-a' })[part]
          : translateTag(part);
        values[name] = values[name] === '—' ? translated : `${values[name]} / ${translated}`;
      } else {
        values.notes.push(translateTag(part));
      }
    });
    return values;
  };

  return Object.entries(paradigm.paradigms).map(([partOfSpeech, forms]) => {
    if (!forms || typeof forms !== 'object' || Array.isArray(forms)) return '';
    const basePartOfSpeech = partOfSpeech.replace(/_\d+$/u, '');
    const displayPartOfSpeech = partOfSpeechLabels[basePartOfSpeech]
      || basePartOfSpeech.replaceAll('_', ' ');
    const parsedForms = Object.entries(forms).map(([key, value]) => ({
      key,
      value,
      fields: splitParadigmKey(key)
    }));
    const isVerb = basePartOfSpeech === 'verb';
    const isNominal = ['noun', 'name', 'adj', 'pron', 'num'].includes(basePartOfSpeech);
    const tenseTags = new Set(['pres', 'impf', 'fut', 'aor', 'perf', 'plup', 'futp', 'past']);
    const hasExplicitTense = parsedForms.some(({ key }) =>
      key.split('.').some(tag => tenseTags.has(tag))
    );
    const hasCase = parsedForms.some(({ key }) =>
      key.split('.').some(tag => ['nom', 'gen', 'dat', 'acc', 'abl', 'voc', 'loc', 'ins'].includes(tag))
    );
    const hasMultipleValues = parsedForms.some(({ value }) => String(value).includes(' / '));
    const columnsForPart = isVerb
      ? [
        ['Persoană', 'person'],
        ['Diateză', 'voice'],
        ['Mod / formă', 'mood'],
        ...(hasExplicitTense ? [['Timp', 'tense']] : []),
        ['Număr', 'number'],
        ['Gen', 'gender'],
        ['Alte indicații', 'notes'],
        [isVerb && hasMultipleValues && !hasExplicitTense ? 'Forme (ordinea sursei)' : 'Formă', 'value']
      ]
      : isNominal
        ? [
          ['Caz', 'case'],
          ['Număr', 'number'],
          ['Gen', 'gender'],
          ['Alte indicații', 'notes'],
          ['Formă', 'value']
        ]
        : [
          ['Grad / formă', 'mood'],
          ...(hasCase ? [['Caz', 'case']] : []),
          ['Număr', 'number'],
          ['Gen', 'gender'],
          ['Alte indicații', 'notes'],
          ['Formă', 'value']
        ];
    const rows = parsedForms.map(({ value, fields }) => {
      const formatValue = String(value).split(' / ').map(form =>
        `<span class="paradigm-form-option">${escapeHtml(form)}</span>`
      ).join('');
      const cellValues = {
        ...fields,
        notes: fields.notes.join(' · ') || '—',
        value: `<span class="paradigm-form-options">${formatValue}</span>`
      };
      return `
        <tr>
          ${columnsForPart.map(([label, field]) => `
            <td class="${field === 'value' ? 'paradigm-form-value' : ''}">
              ${field === 'value' ? cellValues[field] : escapeHtml(cellValues[field] || '—')}
            </td>
          `).join('')}
        </tr>
      `;
    }).join('');
    return `
      <section class="paradigm-block">
        <h2>${escapeHtml(displayPartOfSpeech)}</h2>
        ${isVerb && hasMultipleValues && !hasExplicitTense ? `
          <p class="paradigm-source-note">Sursa grupează mai multe variante și timpuri sub aceeași categorie, fără etichete individuale. Aceste forme sunt păstrate separat mai jos, în ordinea din sursă; timpul lor nu este inventat.</p>
        ` : ''}
        <div class="paradigm-table-wrap">
          <table class="paradigm-table">
            <thead>
              <tr>
                ${columnsForPart.map(([label]) => `<th>${escapeHtml(label)}</th>`).join('')}
              </tr>
            </thead>
            <tbody>${rows}</tbody>
          </table>
        </div>
      </section>
    `;
  }).join('');
}

function getParadigmAnalyses(paradigm, query, language) {
  const normalizedQuery = normalizeParadigmForm(query, language);
  if (!normalizedQuery) return [];

  const partOfSpeechLabels = {
    noun: 'Substantiv',
    verb: 'Verb',
    adj: 'Adjectiv',
    adv: 'Adverb',
    name: 'Nume propriu',
    pron: 'Pronume',
    prep: 'Prepoziție',
    conj: 'Conjuncție',
    interj: 'Interjecție',
    intj: 'Interjecție',
    num: 'Numeral',
    det: 'Determinant',
    article: 'Articol',
    particle: 'Particulă',
    postp: 'Postpoziție',
    prep_phrase: 'Locuțiune prepozițională',
    combining_form: 'Element de compunere',
    contraction: 'Contracție'
  };
  const analyses = [];
  const matchesValue = value => String(value).split(' / ').some(option =>
    normalizeParadigmForm(option.replace(/\s*\([^)]*\)/g, ''), language) === normalizedQuery
  );
  const add = (partOfSpeech, path) => {
    const basePart = partOfSpeech.replace(/_\d+$/u, '');
    analyses.push({
      partOfSpeech: partOfSpeechLabels[basePart] || basePart.replaceAll('_', ' '),
      labels: path.filter(Boolean).map(translateParadigmText)
    });
  };

  for (const [partOfSpeech, block] of Object.entries(paradigm.paradigms || {})) {
    if (!block || typeof block !== 'object' || Array.isArray(block)) continue;

    if (block.moduri) {
      for (const [mood, tenses] of Object.entries(block.moduri)) {
        for (const [tense, voices] of Object.entries(tenses)) {
          for (const [voice, numbers] of Object.entries(voices)) {
            for (const [number, persons] of Object.entries(numbers)) {
              for (const [person, form] of Object.entries(persons)) {
                if (matchesValue(form)) add(partOfSpeech, [mood, tense, voice, person, number]);
              }
            }
          }
        }
      }
    }

    if (block.nepersonale) {
      for (const [type, forms] of Object.entries(block.nepersonale)) {
        for (const [description, form] of Object.entries(forms)) {
          if (matchesValue(form)) add(partOfSpeech, [type, description]);
        }
      }
    }

    if (block.declinare) {
      for (const [grammaticalCase, numbers] of Object.entries(block.declinare)) {
        for (const [number, form] of Object.entries(numbers)) {
          if (matchesValue(form)) add(partOfSpeech, [grammaticalCase, number]);
        }
      }
    }

    if (block.declinare_gen) {
      for (const [gender, cases] of Object.entries(block.declinare_gen)) {
        for (const [grammaticalCase, numbers] of Object.entries(cases)) {
          for (const [number, form] of Object.entries(numbers)) {
            if (matchesValue(form)) add(partOfSpeech, [gender, grammaticalCase, number]);
          }
        }
      }
    }

    if (block.alte_forme) {
      for (const [description, form] of Object.entries(block.alte_forme)) {
        if (matchesValue(form)) add(partOfSpeech, [description]);
      }
    }

    const isStructured = ['moduri', 'nepersonale', 'declinare', 'declinare_gen', 'alte_forme']
      .some(key => key in block);
    if (!isStructured) {
      for (const [description, form] of Object.entries(block)) {
        if (description !== '_c' && matchesValue(form)) {
          add(partOfSpeech, description.split('.'));
        }
      }
    }
  }

  return analyses.filter((analysis, index, values) =>
    values.findIndex(other =>
      other.partOfSpeech === analysis.partOfSpeech
      && other.labels.join('|') === analysis.labels.join('|')
    ) === index
  );
}

function renderEntry(lemmaKey, searchedForm = '') {
  const data = lexiconData[lemmaKey];
  const display = document.getElementById('dictionaryDisplay');
  if (!data) return;
  showingFavoritesPage = false;
  const language = data.lang === 'Greacă Veche' ? 'gr' : 'lat';

  const recentSearchMode = currentMode.endsWith('-rev')
    ? (data.lang === 'Greacă Veche' ? 'greek-dir' : 'latin-dir')
    : currentMode;
  rememberRecentSearch(data.id, recentSearchMode);

  let citationsHtml = '';
  if (data.citations && data.citations.length > 0) {
    citationsHtml += `<div class="section-title">Citate & Atestări Clasice</div>`;
    data.citations.forEach(cit => {
      citationsHtml += `
        <div class="citation-card">
          <div class="citation-original">${cit.text}</div>
          <div class="citation-trans">${cit.trans}</div>
          <div class="citation-source">— ${cit.author}</div>
        </div>
      `;
    });
  }

  let paradigmHtml = '';
  if (data.paradigm && data.paradigm.length > 0) {
    paradigmHtml += `
      <div class="section-title">Paradigmă Gramaticală</div>
      <table class="paradigm-table">
        <thead><tr>${data.paradigm[0].map(h => `<th>${h}</th>`).join('')}</tr></thead>
        <tbody>
          ${data.paradigm.slice(1).map(row => `<tr>${row.map(c => `<td>${c}</td>`).join('')}</tr>`).join('')}
        </tbody>
      </table>
    `;
  }

  const dictionaryParadigmHtml = data.dictionaryParadigm?.length
    ? `<strong>Paradigmă de dicționar:</strong> ${data.dictionaryParadigm.map(form =>
        `<span class="dictionary-paradigm-form">${form}</span>`
      ).join(', ')}`
    : '';

  display.innerHTML = `
    <article class="entry-card">
      <div class="entry-header">
        <div>
          <h1 class="lemma-title">${data.id}</h1>
          <div class="lemma-badges">
            <span class="badge badge-lang">${data.lang}</span>
            <span class="badge badge-pos">${data.pos}</span>
          </div>
        </div>
        <div class="entry-header-actions">
          <button
            class="entry-favorite-button"
            type="button"
            aria-pressed="${isFavoriteWord(data)}"
            aria-label="${isFavoriteWord(data) ? 'Elimină din cuvintele favorite' : 'Adaugă la cuvintele favorite'}"
            title="${isFavoriteWord(data) ? 'Elimină din favorite' : 'Adaugă la favorite'}"
          >${isFavoriteWord(data) ? '★' : '☆'}</button>
          <span class="favorite-status" id="favoriteStatus" role="status" aria-live="polite"></span>
        </div>
      </div>

      ${(data.forms || dictionaryParadigmHtml || data.indicatii || data.etym) ? `
        <div class="etymology-box">
          ${data.forms ? `<strong>Forme canonice:</strong> ${data.forms}<br>` : ''}
          ${dictionaryParadigmHtml ? `${dictionaryParadigmHtml}<br>` : ''}
          ${data.indicatii ? `<strong>Indicații:</strong> ${linkDictionaryReferences(data.indicatii, language)}<br>` : ''}
          ${data.etym ? `<strong>Etimologie & Origine:</strong> ${linkDictionaryReferences(data.etym, language)}` : ''}
        </div>
      ` : ''}

      ${data.redirect ? `<div class="morph-notice active">Formă flexionată. Trimite la: <strong>${createDictionaryReferenceLink(data.redirect, language)}</strong></div>` : ''}

      <aside class="inflection-summary" data-inflection-summary hidden aria-live="polite"></aside>

      <div class="section-title">Definiții & Sensuri (Limba Română)</div>
      <div class="definitions-list">
        ${data.defs.map(definition => `<div class="definition-item">${formatDefinition(definition, language)}</div>`).join('')}
      </div>

      <section class="entry-paradigm" data-entry-paradigm hidden>
        <button
          class="paradigm-toggle"
          type="button"
          aria-expanded="false"
          aria-controls="entryParadigmContent"
        >
          <span class="paradigm-toggle-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24"><path d="M5 4.5h14A1.5 1.5 0 0 1 20.5 6v12A1.5 1.5 0 0 1 19 19.5H5A1.5 1.5 0 0 1 3.5 18V6A1.5 1.5 0 0 1 5 4.5Z"></path><path d="M3.5 10h17M8.5 4.5v15M3.5 14.5h17"></path></svg>
          </span>
          <span class="paradigm-toggle-copy">
            <strong>Paradigmă completă</strong>
            <span>Toate formele flexionare ale cuvântului</span>
          </span>
          <span class="paradigm-toggle-chevron" aria-hidden="true">⌄</span>
        </button>
        <div class="entry-paradigm-content" id="entryParadigmContent" hidden></div>
      </section>

      ${citationsHtml}
      ${paradigmHtml}
      ${renderRelatedWords(data)}
      <p class="dictionary-reference-error" role="status" aria-live="polite" hidden></p>
      <nav class="dictionary-navigation" aria-label="Navigare între cuvinte">
        <button type="button" data-direction="-1">← Anterior</button>
        <button type="button" data-direction="1">Următor →</button>
      </nav>
      <p class="dictionary-navigation-error" role="status" aria-live="polite"></p>
    </article>
  `;

  display.querySelectorAll('[data-related-toggle]').forEach(button => {
    button.addEventListener('click', () => {
      const list = document.getElementById(button.getAttribute('aria-controls'));
      const expanded = button.getAttribute('aria-expanded') === 'true';
      button.setAttribute('aria-expanded', String(!expanded));
      list.hidden = expanded;
    });
  });

  display.querySelector('.entry-favorite-button').addEventListener('click', () => {
    toggleFavoriteWord(lemmaKey);
  });

  if (!data.redirect) {
    const language = data.lang === 'Greacă Veche' ? 'gr' : 'lat';
    const paradigmSection = display.querySelector('[data-entry-paradigm]');
    loadParadigmTable(data.lemmaKey, language).then(paradigm => {
      const summary = display.querySelector('[data-inflection-summary]');
      if (!summary?.isConnected || !paradigm) return;
      const isInflectedSearch = searchedForm
        && normalizeParadigmForm(searchedForm, language) !== normalizeParadigmForm(data.lemmaKey, language);
      const analyses = isInflectedSearch ? getParadigmAnalyses(paradigm, searchedForm, language) : [];
      if (analyses.length) {
        summary.innerHTML = `
          <div class="inflection-summary-form">Forma căutată: <strong>${escapeHtml(searchedForm)}</strong></div>
          ${analyses.map(analysis => `
            <div class="inflection-summary-analysis">
              <span>${escapeHtml(analysis.partOfSpeech)}</span>
              ${analysis.labels.length
                ? ` · ${analysis.labels.map(label => escapeHtml(label)).join(' · ')}`
                : ''}
            </div>
          `).join('')}
        `;
        summary.hidden = false;
      }
      if (!paradigmSection?.isConnected) return;
      const content = paradigmSection.querySelector('.entry-paradigm-content');
      content.innerHTML = renderParadigmTables(paradigm);
      paradigmSection.hidden = false;
      paradigmSection.querySelector('.paradigm-toggle').addEventListener('click', event => {
        const button = event.currentTarget;
        const willOpen = button.getAttribute('aria-expanded') !== 'true';
        button.setAttribute('aria-expanded', String(willOpen));
        button.querySelector('.paradigm-toggle-copy strong').textContent = willOpen
          ? 'Paradigmă deschisă'
          : 'Paradigmă completă';
        button.querySelector('.paradigm-toggle-copy span').textContent = willOpen
          ? 'Ascunde tabelele gramaticale'
          : 'Toate formele flexionare ale cuvântului';
        content.hidden = !willOpen;
      });
    }).catch(error => {
      console.warn(`Nu s-a putut încărca paradigma pentru „${data.lemmaKey}”.`, error);
    });
  }

  display.querySelectorAll('[data-related-lemma]').forEach(link => {
    link.addEventListener('click', event => {
      event.preventDefault();
      openRelatedWord(link.dataset.relatedLemma, link.dataset.relatedLanguage);
    });
  });

  display.querySelectorAll('[data-reference-lemma]').forEach(link => {
    link.addEventListener('click', event => {
      event.preventDefault();
      openDictionaryReference(
        link.dataset.referenceLemma,
        link.dataset.referenceLanguage,
        link
      );
    });
  });

  display.querySelectorAll('.dictionary-navigation button').forEach(button => {
    button.addEventListener('click', () => {
      navigateDictionary(lemmaKey, Number(button.dataset.direction), button);
    });
  });
}

