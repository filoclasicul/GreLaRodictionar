const TEXT_CHAPTER_RENDER_BATCH_SIZE = 80;
const TEXT_BROWSER_HISTORY_KEY = 'grelaroTextBrowser';
let textNavigationLoadId = 0;
let textDirectoryRenderId = 0;
let textNavigationLoading = false;
let authorNamesMapping = { greek_authors: {}, latin_authors: {} };

async function loadAuthorProfiles() {
  try {
    const response = await fetch('data/authors/authors.json', { cache: 'no-store' });
    if (!response.ok) throw new Error(`Răspuns HTTP ${response.status}`);
    const profiles = await response.json();
    if (!profiles || typeof profiles !== 'object' || Array.isArray(profiles)) {
      throw new TypeError('Profilurile autorilor nu au formatul așteptat.');
    }
    const fallbackProfiles = authorProfiles;
    authorProfiles = { ...fallbackProfiles, ...profiles };
    Object.entries(profiles).forEach(([key, profile]) => {
      if (!profile?.image && fallbackProfiles[key]?.image) {
        authorProfiles[key] = {
          ...authorProfiles[key],
          image: fallbackProfiles[key].image
        };
      }
    });
  } catch (error) {
    console.warn('Nu s-au putut încărca profilurile externe ale autorilor.', error);
  }
}

async function loadAuthorNamesMapping() {
  try {
    const response = await fetch('data/authors/author_names_mapping.json', { cache: 'no-store' });
    if (!response.ok) throw new Error(`Răspuns HTTP ${response.status}`);
    authorNamesMapping = await response.json();
  } catch (error) {
    console.warn('Nu s-au putut încărca mapping-ul numelor autorilor.', error);
  }
}

function getDisplayName(authorEnglish, language) {
  if (!authorEnglish) return authorEnglish;

  const mappingKey = language === 'grc' ? 'greek_authors' : language === 'lat' ? 'latin_authors' : '';
  if (!mappingKey) return authorEnglish;
  const mapping = authorNamesMapping[mappingKey] || {};
  const query = normalizeTextSearch(authorEnglish);
  if (mapping[authorEnglish]) return mapping[authorEnglish];

  const mappedEntry = Object.entries(mapping).find(([sourceName, displayName]) => {
    if (normalizeTextSearch(sourceName) === query || normalizeTextSearch(displayName) === query) {
      return true;
    }
    const aliases = authorNamesMapping.search_aliases?.[mappingKey]?.[sourceName] || [];
    return (Array.isArray(aliases) ? aliases : [aliases]).some(alias =>
      normalizeTextSearch(alias) === query
    );
  });
  return mappedEntry?.[1] || authorEnglish;
}

function getCanonicalAuthor(author, languageGroup) {
  const language = languageGroup === 'gr' ? 'grc' : 'lat';
  return getDisplayName(author, language) || author;
}

function getAuthorNameAliases(author, languageGroup) {
  if (!author) return [];
  const mappingKey = languageGroup === 'gr' ? 'greek_authors' : 'latin_authors';
  const mapping = authorNamesMapping[mappingKey] || {};
  const displayName = mapping[author] || author;
  const aliases = new Set([author, displayName]);

  Object.entries(mapping).forEach(([sourceName, mappedName]) => {
    if (normalizeTextSearch(mappedName) === normalizeTextSearch(displayName)) {
      aliases.add(sourceName);
    }
  });

  const configuredAliases = authorNamesMapping.search_aliases?.[mappingKey] || {};
  Object.entries(configuredAliases).forEach(([sourceName, values]) => {
    const sourceDisplay = mapping[sourceName] || sourceName;
    if (normalizeTextSearch(sourceDisplay) === normalizeTextSearch(displayName)) {
      (Array.isArray(values) ? values : [values]).forEach(alias => aliases.add(alias));
    }
  });

  if (languageGroup === 'gr' && typeof transliterateGreek === 'function') {
    [...aliases].forEach(alias => {
      if (/[\u0370-\u03ff\u1f00-\u1fff]/u.test(alias)) {
        aliases.add(transliterateGreek(alias));
      }
    });
  }

  return [...aliases].filter(Boolean);
}

function matchesAuthorName(author, query, languageGroup) {
  const queryVariants = getTextSearchVariants(query, languageGroup);
  return getAuthorNameAliases(author, languageGroup).some(alias =>
    queryVariants.some(variant => normalizeTextSearch(alias).includes(variant))
  );
}

function resolveTextAuthor(value, languageGroup) {
  const normalized = normalizeTextSearch(value);
  if (!normalized) return null;
  return textCatalog.find(entry =>
    entry.languageGroup === languageGroup
    && getAuthorNameAliases(entry.author, languageGroup).some(alias =>
      normalizeTextSearch(alias) === normalized
    )
  )?.author || null;
}

function completeTextExcerpt(value, preferredLimit = 280, maximumLimit = 420) {
  const text = String(value ?? '').replace(/\s+/g, ' ').trim();
  if (!text) return '';
  if (Array.from(text).length <= preferredLimit) return text;

  const punctuation = /[.!?;··](?:["”»'\)]*)?(?:\s|$)/gu;
  const minimumPunctuationEnd = Math.min(preferredLimit, maximumLimit) * 0.65;
  let match;
  let closestMatch = null;
  let closestDistance = Infinity;

  while ((match = punctuation.exec(text)) !== null) {
    const end = punctuation.lastIndex;
    if (end >= minimumPunctuationEnd && end <= maximumLimit) {
      const distance = Math.abs(end - preferredLimit);
      if (distance < closestDistance) {
        closestMatch = end;
        closestDistance = distance;
      }
    }
    if (end > maximumLimit) break;
  }

  if (closestMatch) return text.slice(0, closestMatch).trim();

  const excerpt = Array.from(text).slice(0, preferredLimit).join('');
  const lastSpace = excerpt.lastIndexOf(' ');
  return `${excerpt.slice(0, lastSpace > preferredLimit * 0.65 ? lastSpace : preferredLimit).trimEnd()}…`;
}

function normalizeDailyExcerpt(value) {
  return String(value ?? '')
    .replace(/<[^>]+>/gu, ' ')
    .replace(/\{[^{}]+\}/gu, ' ')
    .replace(/^\s*(?:(?:\[[^\]]+\])|(?:(?:\d+|[IVXLCDM]+)\s*[.)]))\s*/u, '')
    .replace(/^\s*(?:(?:\[[^\]]+\])|(?:(?:\d+|[IVXLCDM]+)\s*[.)]))\s*/u, '')
    .replace(/^\s*\d{1,3}\s+(?=\p{Lu})/u, '')
    .replace(/^\s*(?:CAPUT|LIBER|BOOK|CHAPTER|SECTIO|SECTION)\s+[IVXLCDM\d]+\s*[:.-]?\s*/iu, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function isUsableDailyExcerpt(value) {
  const text = normalizeDailyExcerpt(value);
  const length = Array.from(text).length;
  const letters = (text.match(/[\p{L}\p{M}]/gu) || []).length;
  const words = (text.match(/[\p{L}\p{M}]+(?:[’'][\p{L}\p{M}]+)*/gu) || []).length;
  const clean = isCleanDailyExcerptChunk(text);
  return length >= 150
    && length <= 520
    && words >= 16
    && letters >= 70
    && clean;
}

function isCleanDailyExcerptChunk(value) {
  const text = normalizeDailyExcerpt(value);
  const length = Array.from(text).length;
  const letters = (text.match(/[\p{L}\p{M}]/gu) || []).length;
  const upper = (text.match(/\p{Lu}/gu) || []).length;
  const looksLikeHeading = /^(?:CAPUT|LIBER|SECTIO|SECTION|BOOK|CHAPTER|INCIPIT|EXPLICIT|THE LATIN LIBRARY)\b/iu.test(text)
    || /^[IVXLCDM\d]+[.)-]\s*[A-ZΑ-Ω][^.]{0,45}$/u.test(text)
    || /^(?:[A-ZȚȘĂÎÂΑ-Ω][A-ZȚȘĂÎÂΑ-Ω\d\s,.:;()'-]{8,})$/u.test(text)
    || (upper / Math.max(letters, 1) > 0.55 && length < 180);
  return length > 0
    && letters >= 15
    && !looksLikeHeading
    && !/^(?:www\.|https?:\/\/|the latin library$)/iu.test(text);
}

function buildDailyExcerpt(paragraphs, startIndex) {
  const chunks = [];
  let length = 0;
  for (let index = startIndex; index < paragraphs.length && chunks.length < 3; index += 1) {
    const text = normalizeDailyExcerpt(paragraphs[index]);
    if (!isCleanDailyExcerptChunk(text)) continue;
    chunks.push(text);
    length += Array.from(text).length;
    if (length >= 220 || length > 360) break;
  }
  const joined = chunks.join(' ');
  return isUsableDailyExcerpt(joined) ? joined : '';
}

function normalizeTextSearch(value) {
  return String(value)
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLocaleLowerCase('ro')
    .replace(/\s+/g, ' ')
    .trim();
}

function getTextSearchVariants(query, languageGroup) {
  const variants = new Set([normalizeTextSearch(query)]);
  if (languageGroup === 'gr') {
    variants.add(normalizeTextSearch(transliterateGreekInput(query).text));
  }
  return [...variants].filter(Boolean);
}

function matchesTextSearch(text, query, languageGroup) {
  const normalizedText = normalizeTextSearch(text);
  return getTextSearchVariants(query, languageGroup)
    .some(variant => normalizedText.includes(variant));
}

function matchesTextTitlePrefix(title, query, languageGroup) {
  const normalizedTitle = normalizeTextSearch(title);
  return getTextSearchVariants(query, languageGroup)
    .some(variant => normalizedTitle.startsWith(variant));
}

function matchesCatalogSearch(searchKey, queryKey) {
  if (!searchKey || !queryKey) return false;
  return searchKey.startsWith(queryKey)
    || searchKey.split(' ').some(word => word.startsWith(queryKey));
}

function getTextSearchWordCount(query) {
  return (String(query).match(/[\p{L}\p{M}\p{N}]+(?:[’'][\p{L}\p{M}\p{N}]+)*/gu) || []).length;
}

function findTextPhraseParagraphMatches(entry, query) {
  const referenceQuery = isTextReferenceQuery(query);
  if (!referenceQuery && getTextSearchWordCount(query) < 4) return [];

  const variants = getTextSearchVariants(query, entry.languageGroup);
  const matches = [];
  entry.chapters.forEach(chapter => {
    if (referenceQuery && Array.isArray(chapter.segments)) {
      chapter.segments.forEach((segment, segmentIndex) => {
        const normalizedReference = normalizeTextSearch(segment.search || segment.label || '');
        if (variants.some(variant => normalizedReference.includes(variant))) {
          matches.push({
            chapter,
            paragraph: segment.text,
            paragraphIndex: segmentIndex,
            reference: segment.label
          });
        }
      });
      return;
    }
    chapter.paragraphs.forEach((paragraph, paragraphIndex) => {
      const normalizedParagraph = normalizeTextSearch(paragraph);
      if (variants.some(variant => normalizedParagraph.includes(variant))) {
        matches.push({
          chapter,
          paragraph,
          paragraphIndex
        });
      }
    });
  });
  return matches;
}

function isTextReferenceQuery(query) {
  const value = normalizeTextSearch(query);
  return /\b(stephanus|bekker|pagina?|capitol|sectiune|subsectiune|paragraf|vers|linia|linea|card)\b/.test(value)
    || /\b\d{2,4}[a-z]\b/.test(value)
    || /^§\s*\d/.test(String(query).trim());
}

function validateTextDatabase(data) {
  if (!Array.isArray(data)) {
    throw new TypeError('Baza de texte trebuie să fie o listă.');
  }

  data.forEach((entry, index) => {
    const pathParts = typeof entry?.path === 'string' ? entry.path.split('/') : [];
    const languageGroup = getTextLanguageGroup(entry?.path);
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)
      || typeof entry.path !== 'string' || !entry.path.trim()
      || !/\.(xml|json)$/i.test(entry.path)
      || !languageGroup
      || pathParts.some(part => !part || part === '.' || part === '..')) {
      throw new TypeError(`Documentul de la poziția ${index + 1} nu are formatul așteptat.`);
    }
  });

  return data;
}

function getTextLanguageGroup(path) {
  const collection = typeof path === 'string' ? path.split('/')[0] : '';
  if (collection === 'gr' || collection === 'perseus_greaca' || collection === 'texte_greaca') return 'gr';
  if (collection === 'lat' || collection === 'perseus_latina' || collection === 'texte_latina') return 'lat';
  return '';
}

function textDocumentUrl(reference) {
  const path = reference.path.split('/').map(encodeURIComponent).join('/');
  return `data/texte/${path}`;
}

function getTextAuthorProfile(reference) {
  const pathParts = reference.path.split('/');
  const collection = pathParts[0];
  if (!['gr', 'lat', 'perseus_greaca', 'perseus_latina'].includes(collection)) return null;
  const authorFolder = pathParts[1];
  if (reference.path.includes('/phi0478.')) return null;
  return authorProfiles[authorFolder] || null;
}

function getTextLanguage(languageCode, languageGroup) {
  if (languageCode === 'lat') return 'Latină';
  if (languageCode === 'grc' || languageCode === 'gr') return 'Greacă veche';
  return languageCode || (languageGroup === 'lat' ? 'Latină' : 'Greacă veche');
}

function normalizeTeiXmlEntities(content) {
  const decoder = document.createElement('textarea');
  const xmlEntities = new Set(['amp', 'lt', 'gt', 'quot', 'apos']);
  return content.replace(/&([A-Za-z][A-Za-z0-9]+);/g, (entity, name) => {
    if (xmlEntities.has(name)) return entity;
    decoder.innerHTML = entity;
    const decoded = decoder.value;
    if (decoded === entity) return entity;
    return Array.from(decoded, character => `&#${character.codePointAt(0)};`).join('');
  });
}

function loadTeiText(reference, content) {
  const xml = new DOMParser().parseFromString(normalizeTeiXmlEntities(content), 'application/xml');
  if (xml.getElementsByTagName('parsererror').length) {
    throw new TypeError(`Fișierul ${reference.path} nu conține XML valid.`);
  }

  const allElements = (root, localName) => {
    const elements = root.getElementsByTagNameNS('*', localName);
    return Array.from(elements.length ? elements : root.getElementsByTagName(localName));
  };
  const firstElement = (root, localName) =>
    root.getElementsByTagNameNS('*', localName)[0]
    || root.getElementsByTagName(localName)[0]
    || null;
  const elementText = element => element?.textContent?.replace(/\s+/g, ' ').trim() || '';
  const prepareCleanTeiClone = (element, preserveMarkers = false) => {
    if (!element) return '';
    const clone = element.cloneNode(true);
    const markerNodes = preserveMarkers
      ? Array.from(clone.querySelectorAll('milestone, pb, lb'))
      : [];
    const markerTokens = markerNodes.map((marker, index) => {
      const metadata = {
        tag: marker.localName || marker.tagName.toLowerCase(),
        unit: marker.getAttribute('unit') || '',
        subtype: marker.getAttribute('subtype') || '',
        resp: marker.getAttribute('resp') || '',
        n: marker.getAttribute('n') || marker.getAttribute('xml:id') || ''
      };
      marker.replaceWith(document.createTextNode(`\uE000${index}\uE001`));
      return metadata;
    });
    clone.querySelectorAll(`note, ${preserveMarkers ? '' : 'pb, milestone, '}gap, del, ref, bibl, desc`)
      .forEach(unwanted => unwanted.remove());
    clone.querySelectorAll('app')
      .forEach(appElement => {
        const lem = appElement.querySelector('lem');
        if (lem) appElement.replaceChildren(lem.cloneNode(true));
        else appElement.querySelectorAll('rdg, wit').forEach(child => child.remove());
      });
    clone.querySelectorAll('choice')
      .forEach(choice => {
        const preferred = choice.querySelector('corr, expan, reg');
        if (preferred) choice.replaceChildren(preferred.cloneNode(true));
        else choice.querySelectorAll('abbr, ex, orig, sic').forEach(child => child.remove());
      });
    clone.querySelectorAll('foreign')
      .forEach(foreign => {
        const language = foreign.getAttribute('xml:lang') || foreign.getAttribute('lang');
        if (language === 'grc' || language === 'gr') foreign.remove();
      });
    clone.querySelectorAll('num')
      .forEach(number => {
        const value = number.getAttribute('n');
        const rendered = number.textContent || '';
        if (value && /[^A-Za-zÀ-ÖØ-öø-ÿ0-9.,\s]/.test(rendered)) {
          number.replaceWith(document.createTextNode(value));
        }
      });
    return { clone, markerTokens };
  };
  const cleanTextContent = element => {
    if (!element) return '';
    return prepareCleanTeiClone(element).clone.textContent.replace(/\s+/g, ' ').trim();
  };
  const referenceLabels = {
    stephpage: 'Stephanus',
    casaubonpage: 'Casaubon',
    reiskpage: 'Reiske',
    chapter: 'Capitol',
    altchapter: 'Capitol alternativ',
    section: 'Secțiune',
    subsection: 'Subsecțiune',
    paragraph: 'Paragraf',
    verse: 'Vers',
    line: 'Linia',
    tlnum: 'Linia',
    lineno: 'Linia',
    loebline: 'Linia Loeb',
    altline: 'Linia alt.',
    book: 'Carte',
    part: 'Parte',
    fragment: 'Fragment',
    page: 'Pagina',
    card: 'Card',
    entry: 'Intrare'
  };
  const markerReference = marker => {
    const unit = (marker.unit || '').trim();
    const number = (marker.n || '').trim();
    if (marker.tag === 'lb' && number) return { key: 'line', label: 'Linia', value: number };
    if (marker.tag === 'pb' && number) {
      return { key: 'page', label: 'Pagina', value: number.replace(/^p[.:]?\s*/i, '') };
    }
    if (!number) return null;
    const normalizedUnit = unit.toLowerCase();
    const isBekker = /bekker/i.test(marker.resp || '') || normalizedUnit === 'bekker_page';
    const isStephanus = /stephanus|stephan/i.test(marker.resp || '')
      || normalizedUnit.includes('steph');
    if (isBekker) return { key: 'bekker', label: 'Bekker', value: number };
    if (isStephanus) return { key: 'stephanus', label: 'Stephanus', value: number };
    const label = referenceLabels[unit] || referenceLabels[normalizedUnit] || unit.replace(/[_-]+/g, ' ');
    return { key: normalizedUnit || marker.tag, label: label || marker.tag, value: number };
  };
  const structuralReferences = element => {
    const references = [];
    let parent = element;
    while (parent && parent !== body) {
      if (parent !== element && (parent.localName === 'div' || parent.tagName === 'div')) {
        const subtype = parent.getAttribute('subtype') || '';
        const number = parent.getAttribute('n') || '';
        const label = referenceLabels[subtype] || referenceLabels[subtype.toLowerCase()];
        if (number && label) references.unshift({ key: subtype.toLowerCase(), label, value: number });
      }
      parent = parent.parentElement;
    }
    return references;
  };
  const mergeReferences = references => {
    const merged = new Map();
    references.filter(Boolean).forEach(reference => {
      merged.set(reference.key, reference);
    });
    return [...merged.values()].filter(reference => reference.value);
  };
  const extractSegmentedElements = (root, elements = null) => {
    const markerState = new Map();
    const segments = [];
    const processElement = element => {
      const structural = structuralReferences(element);
      const localName = element.localName || element.tagName.toLowerCase();
      const sourceVerseNumber = localName === 'l' ? element.getAttribute('n') || '' : '';
      const verseReference = sourceVerseNumber
        ? { key: 'verse', label: 'Vers', value: sourceVerseNumber }
        : null;
      const { clone, markerTokens } = prepareCleanTeiClone(element, true);
      const text = clone.textContent || '';
      const pieces = text.split(/\uE000(\d+)\uE001/g);
      let buffer = '';
      const isParagraph = localName === 'p';
      const paragraphReferences = new Map(mergeReferences([...markerState.values(), ...structural, verseReference])
        .map(reference => [reference.key, reference]));
      const flush = () => {
        const normalized = buffer.replace(/\s+/g, ' ').trim();
        if (normalized) {
          const references = mergeReferences([...markerState.values(), ...structural, verseReference]);
          const label = references.map(reference => `${reference.label} ${reference.value}`).join(' · ');
          segments.push({
            text: normalized,
            references,
            verseNumber: verseReference?.value || '',
            label,
            search: references.map(reference => `${reference.label} ${reference.value}`).join(' ')
          });
        }
        buffer = '';
      };
      pieces.forEach((piece, index) => {
        if (index % 2 === 0) {
          buffer += piece;
          return;
        }
        const markerHasLeadingText = buffer.replace(/\s+/g, '').length > 0;
        if (!isParagraph) flush();
        const marker = markerTokens[Number(piece)];
        if (!marker) return;
        const reference = markerReference(marker)
          || (marker.tag === 'pb' ? { key: 'page', label: 'Pagina', value: marker.n } : null);
        if (reference) markerState.set(reference.key, reference);
        if (reference && isParagraph && !markerHasLeadingText) {
          paragraphReferences.set(reference.key, reference);
        }
      });
      if (isParagraph) {
        const normalized = buffer.replace(/\s+/g, ' ').trim();
        if (normalized) {
          const references = [...paragraphReferences.values()];
          const label = references.map(reference => `${reference.label} ${reference.value}`).join(' · ');
          segments.push({
            text: normalized,
            references,
            verseNumber: verseReference?.value || '',
            label,
            search: references.map(reference => `${reference.label} ${reference.value}`).join(' ')
          });
        }
        return;
      }
      flush();
    };
    if (elements) {
      elements.forEach(processElement);
      return segments;
    }

    const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT);
    let node = walker.nextNode();
    while (node) {
      const localName = node.localName || node.tagName.toLowerCase();
      const enclosingContent = node.parentElement?.closest('p, l');
      if ((localName === 'p' || localName === 'l') && !enclosingContent) {
        processElement(node);
      } else if (!enclosingContent && ['milestone', 'pb', 'lb'].includes(localName)) {
        const reference = markerReference({
          tag: localName,
          unit: node.getAttribute('unit') || '',
          subtype: node.getAttribute('subtype') || '',
          resp: node.getAttribute('resp') || '',
          n: node.getAttribute('n') || node.getAttribute('xml:id') || ''
        }) || (localName === 'pb'
          ? { key: 'page', label: 'Pagina', value: node.getAttribute('n') || '' }
          : localName === 'lb'
            ? { key: 'line', label: 'Linia', value: node.getAttribute('n') || '' }
            : null);
        if (reference?.value) markerState.set(reference.key, reference);
      }
      node = walker.nextNode();
    }
    return segments;
  };

  const textElement = firstElement(xml, 'text');
  const body = firstElement(xml, 'body');
  if (!textElement || !body) {
    throw new TypeError(`Fișierul ${reference.path} nu conține un text TEI complet.`);
  }

  const title = elementText(firstElement(xml, 'title')) || reference.title || '';
  const author = elementText(firstElement(xml, 'author')) || reference.author || '';
  const source = elementText(firstElement(xml, 'authority'));
  const licenseElement = firstElement(xml, 'licence');
  const monograph = firstElement(xml, 'monogr');
  const collectionTitle = monograph ? elementText(firstElement(monograph, 'title')) : '';
  const volumeElement = allElements(xml, 'biblScope')
    .find(scope => scope.getAttribute('unit') === 'volume');
  const volume = volumeElement?.textContent?.trim() || '1';
  const languageCode = textElement.getAttributeNS('http://www.w3.org/XML/1998/namespace', 'lang');
  const languageGroup = getTextLanguageGroup(reference.path);
  const language = getTextLanguage(languageCode, languageGroup);
  const authorProfile = getTextAuthorProfile(reference);
  const bodyDivisions = allElements(body, 'div');
  const hasTextContent = element =>
    element.getElementsByTagNameNS('*', 'p').length > 0
    || element.getElementsByTagNameNS('*', 'l').length > 0
    || element.getElementsByTagName('p').length > 0
    || element.getElementsByTagName('l').length > 0;
  const chapterDivisions = bodyDivisions
    .filter(section => {
      const subtype = section.getAttribute('subtype');
      const number = section.getAttribute('n');
      if (subtype !== 'chapter' || !number) return false;
      const hasChildChapter = Array.from(section.children)
        .some(child => (child.localName === 'div' || child.tagName === 'div')
          && child.getAttribute('subtype') === 'chapter');
      return !hasChildChapter && hasTextContent(section);
    })
    .map((section, index) => {
      const segments = extractSegmentedElements(section);
      const chapterText = segments.map(segment => segment.text);
      const heading = Array.from(section.children)
        .find(child => child.localName === 'head');
      return {
        number: String(index + 1),
        heading: heading ? cleanTextContent(heading) : '',
        paragraphs: chapterText,
        segments,
        text: chapterText.join('\n\n')
      };
    })
    .filter(chapter => chapter.text);

  let chapters = chapterDivisions;
  if (!chapters.length) {
    const paragraphElements = allElements(body, 'p');
    const milestones = allElements(body, 'milestone')
      .filter(milestone =>
        milestone.getAttribute('unit') === 'chapter'
        && /^\d+(?:[.:]\d+)*$/.test(milestone.getAttribute('n') || '')
      );
    chapters = milestones.map((milestone, index) => {
      const number = milestone.getAttribute('n');
      const startParagraph = paragraphElements.findIndex(paragraph => paragraph.contains(milestone));
      const nextMilestone = milestones[index + 1];
      const endParagraph = nextMilestone
        ? paragraphElements.findIndex(paragraph => paragraph.contains(nextMilestone))
        : paragraphElements.length;
      const selectedParagraphs = paragraphElements
        .slice(startParagraph >= 0 ? startParagraph : 0, endParagraph > startParagraph ? endParagraph : paragraphElements.length);
      const segments = extractSegmentedElements(null, selectedParagraphs);
      const chapterParagraphs = segments.map(segment => segment.text);
      return {
        number,
        heading: '',
        paragraphs: chapterParagraphs,
        segments,
        text: chapterParagraphs.join('\n\n')
      };
    }).filter(chapter => chapter.text);

    if (!chapters.length) {
      chapters = bodyDivisions
        .filter(section => {
          if (section.getAttribute('subtype') !== 'section') return false;
          if (!/^\d+(?:[.:]\d+)*$/.test(section.getAttribute('n') || '')) return false;
          let parent = section.parentElement;
          let nestedInDivision = false;
          while (parent && parent !== body) {
            if ((parent.localName === 'div' || parent.tagName === 'div')
              && ['chapter', 'section', 'book'].includes(parent.getAttribute('subtype'))) {
              nestedInDivision = true;
              break;
            }
            parent = parent.parentElement;
          }
          return !nestedInDivision && hasTextContent(section);
        })
        .map(section => {
          const segments = extractSegmentedElements(section);
          const heading = Array.from(section.children)
            .find(child => child.localName === 'head');
          const chapterText = segments.map(segment => segment.text);
          return {
            number: section.getAttribute('n'),
            heading: heading ? cleanTextContent(heading) : '',
            paragraphs: chapterText,
            segments,
            text: chapterText.join('\n\n')
          };
        })
        .filter(chapter => chapter.text);
    }

    if (!chapters.length) {
      const numberedCandidates = bodyDivisions
        .filter(section => {
          const number = section.getAttribute('n');
          const hasChildDivision = Array.from(section.children)
            .some(child => child.localName === 'div' || child.tagName === 'div');
          return number && !hasChildDivision && hasTextContent(section)
            && (section.getAttribute('subtype') === 'section'
              || section.getAttribute('subtype') === 'poem'
              || /^\d+(?:[.:]\d+)*$/.test(number));
        });
      const numberedLabelCounts = numberedCandidates.reduce((counts, section) => {
        const number = section.getAttribute('n');
        counts.set(number, (counts.get(number) || 0) + 1);
        return counts;
      }, new Map());
      chapters = numberedCandidates
        .map((section, index) => {
          const segments = extractSegmentedElements(section);
          const heading = Array.from(section.children)
            .find(child => child.localName === 'head');
          const headingText = heading ? cleanTextContent(heading) : '';
          const chapterText = segments.map(segment => segment.text);
          const sourceNumber = section.getAttribute('n');
          return {
            number: numberedLabelCounts.get(sourceNumber) > 1
              ? String(index + 1)
              : sourceNumber,
            heading: headingText,
            paragraphs: chapterText,
            segments,
            text: chapterText.join('\n\n')
          };
        })
        .filter(chapter => chapter.text);
    }
  }

  if (!chapters.length) {
    const fallbackSegments = extractSegmentedElements(body);
    const fallbackContent = fallbackSegments.map(segment => segment.text);
    if (fallbackContent.length) {
      chapters = [{ number: '1', heading: '', paragraphs: fallbackContent, segments: fallbackSegments, text: fallbackContent.join('\n\n') }];
    }
  }
  const chapterNumberCounts = chapters.reduce((counts, chapter) => {
    counts.set(chapter.number, (counts.get(chapter.number) || 0) + 1);
    return counts;
  }, new Map());
  if ([...chapterNumberCounts.values()].some(count => count > 1)) {
    chapters = chapters.map((chapter, index) => ({
      ...chapter,
      number: String(index + 1)
    }));
  }
  const text = chapters.map(chapter => chapter.text).join('\n\n')
    || cleanTextContent(body);

  if (!title || !text) {
    throw new TypeError(`Fișierul ${reference.path} nu conține titlu sau text.`);
  }

  return {
    path: reference.path,
    title,
    author: authorProfile?.name || author || '',
    language,
    languageGroup,
    source: source || '',
    license: licenseElement?.textContent?.trim() || '',
    licenseUrl: licenseElement?.getAttribute('target') || '',
    collectionTitle,
    volume,
    chapters,
    text
  };
}

function getCompactTextReference(segment) {
  const references = segment.references || [];
  const priority = ['stephanus', 'bekker', 'verse', 'line', 'section', 'chapter', 'paragraph', 'page'];
  const selected = priority.map(key => references.find(reference => reference.key === key))
    .filter(Boolean);
  if (!selected.length) return segment.label || '';
  return selected[0].value;
}

function parseJsonText(reference, data) {
  if (!data || typeof data !== 'object' || Array.isArray(data)) {
    throw new TypeError(`Fișierul ${reference.path} trebuie să conțină un obiect JSON.`);
  }

  const languageGroup = getTextLanguageGroup(reference.path);
  const authorProfile = getTextAuthorProfile(reference);
  const title = reference.title
    || (typeof data.title === 'string' ? data.title.trim() : '')
    || '';
  const author = authorProfile?.name
    || reference.author
    || (typeof data.author === 'string' ? data.author.trim() : '')
    || '';
  const normalizeParagraphs = (value, label) => {
    if (value === undefined) return [];
    if (!Array.isArray(value) || value.some(paragraph => typeof paragraph !== 'string')) {
      throw new TypeError(`${label} din ${reference.path} trebuie să fie o listă de texte.`);
    }
    return value.map(paragraph => paragraph.trim()).filter(Boolean);
  };
  const splitText = value => typeof value === 'string'
    ? value.split(/\n\s*\n/).map(paragraph => paragraph.trim()).filter(Boolean)
    : [];
  const parseChapter = (chapter, index) => {
    if (!chapter || typeof chapter !== 'object' || Array.isArray(chapter)) {
      throw new TypeError(`Capitolul ${index + 1} din ${reference.path} nu este un obiect.`);
    }
    const paragraphs = chapter.paragraphs === undefined
      ? splitText(chapter.text)
      : normalizeParagraphs(chapter.paragraphs, `Paragrafele capitolului ${index + 1}`);
    const segments = Array.isArray(chapter.segments)
      ? chapter.segments.filter(segment => segment && typeof segment.text === 'string')
        .map(segment => ({
          text: segment.text.trim(),
          references: Array.isArray(segment.references) ? segment.references : [],
          label: typeof segment.label === 'string' ? segment.label.trim() : '',
          search: typeof segment.search === 'string' ? segment.search.trim() : ''
        }))
        .filter(segment => segment.text)
      : [];
    return {
      number: String(chapter.number || index + 1),
      heading: typeof chapter.heading === 'string' ? chapter.heading.trim() : '',
      paragraphs,
      segments,
      text: paragraphs.join('\n\n')
    };
  };

  let chapters = [];
  if (data.chapters !== undefined) {
    if (!Array.isArray(data.chapters)) {
      throw new TypeError(`Câmpul chapters din ${reference.path} trebuie să fie o listă.`);
    }
    chapters = data.chapters.map(parseChapter).filter(chapter => chapter.text);
  } else {
    const paragraphs = data.paragraphs === undefined
      ? splitText(typeof data.text === 'string' ? data.text : '')
      : normalizeParagraphs(data.paragraphs, `Paragrafele din ${reference.path}`);
    if (paragraphs.length) {
      chapters = [{ number: '1', heading: '', paragraphs, text: paragraphs.join('\n\n') }];
    }
  }

  const text = chapters.map(chapter => chapter.text).join('\n\n');
  if (!title || !text) {
    throw new TypeError(`Fișierul ${reference.path} nu conține titlu sau text.`);
  }

  return {
    path: reference.path,
    title,
    author,
    language: getTextLanguage(data.language, languageGroup),
    languageGroup,
    source: typeof data.source === 'string' ? data.source.trim() : '',
    license: typeof data.license === 'string' ? data.license.trim() : '',
    licenseUrl: typeof data.licenseUrl === 'string' ? data.licenseUrl.trim() : '',
    collectionTitle: typeof data.collectionTitle === 'string' ? data.collectionTitle.trim() : '',
    volume: data.volume === undefined ? '1' : String(data.volume),
    chapters,
    text
  };
}

async function loadTextDocument(reference) {
  const response = await fetch(textDocumentUrl(reference));
  if (!response.ok) throw new Error(`Nu s-a putut încărca ${reference.path}: HTTP ${response.status}`);

  const content = await response.text();
  if (/\.json$/i.test(reference.path)) {
    let data;
    try {
      data = JSON.parse(content);
    } catch (error) {
      throw new TypeError(`Fișierul ${reference.path} nu conține JSON valid.`, { cause: error });
    }
    return parseJsonText(reference, data);
  }
  return loadTeiText(reference, content);
}

function setTextsSearchStatus(message, state = '') {
  textsSearchStatus.textContent = message;
  textsSearchStatus.hidden = !message;
  if (state) textsSearchStatus.dataset.state = state;
  else delete textsSearchStatus.dataset.state;
}

function createTextResultCard(entry, query, phraseMatches = []) {
  const card = document.createElement('article');
  card.className = 'texts-result-card';

  const title = document.createElement('h2');
  title.textContent = entry.title;
  const meta = document.createElement('p');
  meta.className = 'texts-result-meta';
  const displayAuthor = getDisplayName(entry.author, entry.language);
  meta.textContent = [displayAuthor, entry.language].filter(Boolean).join(' · ');
  const normalizedText = normalizeTextSearch(entry.text);
  card.append(title, meta);

  if (phraseMatches.length) {
    phraseMatches.forEach(match => {
      const location = document.createElement('p');
      location.className = 'texts-result-location';
      location.textContent = match.reference
        ? `Volumul ${entry.volume} · Capitolul ${match.chapter.number} · ${match.reference}`
        : `Volumul ${entry.volume} · Capitolul ${match.chapter.number} · Segmentul ${match.paragraphIndex + 1}`;

      const excerpt = document.createElement('p');
      excerpt.className = 'texts-result-excerpt texts-result-phrase';
      excerpt.textContent = completeTextExcerpt(match.paragraph, 360, 520);

      const openButton = document.createElement('button');
      openButton.type = 'button';
      openButton.className = 'texts-result-open';
      openButton.textContent = 'Deschide la locul găsit';
      openButton.addEventListener('click', () => openTextSearchMatch(entry, match, query));

      card.append(location, excerpt, openButton);
    });
  } else {
    const matchPosition = getTextSearchVariants(query, entry.languageGroup)
      .map(variant => normalizedText.indexOf(variant))
      .find(position => position >= 0) ?? -1;
    const start = matchPosition > 120 ? matchPosition - 120 : 0;
    const end = Math.min(entry.text.length, start + 480);
    const excerptText = entry.text.slice(start, end);
    const excerpt = document.createElement('p');
    excerpt.className = 'texts-result-excerpt';
    const completeExcerpt = completeTextExcerpt(excerptText);
    excerpt.textContent = `${start > 0 ? '…' : ''}${completeExcerpt}${end < entry.text.length && !/[.!?;··]\s*$/.test(completeExcerpt) ? '…' : ''}`;
    card.appendChild(excerpt);
  }

  const openButton = document.createElement('button');
  openButton.type = 'button';
  openButton.className = 'texts-result-open';
  openButton.textContent = 'Deschide textul integral';
  openButton.addEventListener('click', () => openTextDocumentFromResult(entry, query));
  card.appendChild(openButton);

  return card;
}

function createTextBrowseCard(title, detail, onClick, options = {}) {
  const card = document.createElement('div');
  card.className = 'texts-browse-card';
  const openButton = document.createElement('button');
  openButton.className = 'texts-browse-card-open';
  openButton.type = 'button';

  const cardInner = document.createElement('div');
  cardInner.className = 'texts-browse-card-inner';

  if (options.imageUrl) {
    const imageWrap = document.createElement('div');
    imageWrap.className = 'texts-browse-card-image';
    const image = document.createElement('img');
    image.src = options.imageUrl;
    image.alt = options.alt || title;
    image.loading = 'lazy';
    image.decoding = 'async';
    image.crossOrigin = 'anonymous';
    image.addEventListener('error', () => {
      imageWrap.replaceChildren();
      imageWrap.textContent = '🏛️';
      imageWrap.classList.add('is-fallback');
      imageWrap.setAttribute('aria-label', 'Imagine indisponibilă');
    }, { once: true });
    imageWrap.appendChild(image);
    cardInner.appendChild(imageWrap);
  } else if (options.icon) {
    const iconWrap = document.createElement('div');
    iconWrap.className = 'texts-browse-card-image';
    iconWrap.classList.add('is-fallback');
    iconWrap.textContent = options.icon;
    cardInner.appendChild(iconWrap);
  }

  const textContent = document.createElement('div');
  textContent.className = 'texts-browse-card-copy';

  const titleElement = document.createElement('span');
  titleElement.className = 'texts-browse-card-title';
  titleElement.textContent = title;

  const detailElement = document.createElement('span');
  detailElement.className = 'texts-browse-card-detail';
  detailElement.textContent = detail;

  textContent.append(titleElement, detailElement);
  if (options.years) {
    const yearsElement = document.createElement('span');
    yearsElement.className = 'texts-browse-card-years';
    yearsElement.textContent = options.years;
    textContent.appendChild(yearsElement);
  }

  cardInner.appendChild(textContent);
  openButton.appendChild(cardInner);
  openButton.addEventListener('click', onClick);
  if (typeof options.preload === 'function') {
    let preloadStarted = false;
    let preloadTimer = 0;
    const preload = () => {
      if (preloadStarted) return;
      preloadStarted = true;
      window.clearTimeout(preloadTimer);
      options.preload();
    };
    openButton.addEventListener('pointerenter', () => {
      if (!preloadStarted) preloadTimer = window.setTimeout(preload, 120);
    });
    openButton.addEventListener('pointerleave', () => window.clearTimeout(preloadTimer));
    openButton.addEventListener('pointerdown', preload);
    openButton.addEventListener('focus', preload);
  }
  card.appendChild(openButton);
  if (options.favorite) card.appendChild(createTextFavoriteButton(options.favorite));
  return card;
}

function addTextBreadcrumb(label, action = null) {
  if (textsBreadcrumbs.childElementCount) {
    const separator = document.createElement('span');
    separator.setAttribute('aria-hidden', 'true');
    separator.textContent = '›';
    textsBreadcrumbs.appendChild(separator);
  }

  if (action) {
    const button = document.createElement('button');
    button.className = 'texts-breadcrumb-button';
    button.type = 'button';
    button.textContent = label;
    button.addEventListener('click', action);
    textsBreadcrumbs.appendChild(button);
  } else {
    const current = document.createElement('span');
    current.textContent = label;
    current.setAttribute('aria-current', 'page');
    textsBreadcrumbs.appendChild(current);
  }
}

function getTextWorks(author, languageGroup = textNavigation.languageGroup) {
  const works = new Map();
  const records = (textCatalog.length ? textCatalog : textDatabase)
    .filter(entry => entry.author === author && entry.languageGroup === languageGroup)
    .map(entry => textDocumentCache.get(entry.path) || entry);
  records.forEach(entry => {
    const key = normalizeWorkTitle(entry.title, author);
    if (!works.has(key)) works.set(key, { title: formatWorkTitle(entry.title, author), records: [] });
    works.get(key).records.push(entry);
  });
  const collator = new Intl.Collator(languageGroup === 'gr' ? 'el' : 'en', {
    sensitivity: 'base',
    numeric: true
  });
  const sourcePriority = path => /^perseus_/.test(path) ? 0
    : path.startsWith('texte_greaca/1_') || path.startsWith('texte_latina/2_') ? 1
      : path.startsWith('texte_greaca/3_') || path.startsWith('texte_latina/4_') ? 2
        : 3;
  const workEntries = [...works.values()].map(work => ({
    ...work,
    records: selectPreferredWorkRecords(work.records, sourcePriority)
  }));
  const favoriteByTitle = new Map(workEntries.map(work => [
    work.title,
    isTextFavorite(createTextFavorite('work', {
      languageGroup,
      author,
      work: work.title,
      title: work.title
    }))
  ]));
  return workEntries.sort((left, right) => {
    const leftFavorite = favoriteByTitle.get(left.title);
    const rightFavorite = favoriteByTitle.get(right.title);
    if (leftFavorite !== rightFavorite) return leftFavorite ? -1 : 1;
    return collator.compare(left.title, right.title);
  });
}

function normalizeWorkTitle(title, author = '') {
  let normalized = normalizeTextSearch(title)
    .replace(/^(?:p ovidius naso|ovid)\s+/u, '');
  const authorKey = normalizeTextAuthorIdentity(author);
  if (authorKey === 'publius ovidius naso') {
    const ovidAliases = {
      epistulae: 'heroides',
      heroides: 'heroides',
      amor1: 'amores',
      amor2: 'amores',
      amor3: 'amores'
    };
    normalized = ovidAliases[normalized] || normalized;
  }
  const aliases = [
    [/^amor\d*$/u, 'amores'],
    [/^artis\d*$/u, 'ars amatoria'],
    [/^fasti\d*$/u, 'fasti'],
    [/^ponti?\d*$/u, 'ex ponto'],
    [/^trist\d*$/u, 'tristia']
  ];
  const alias = aliases.find(([pattern]) => pattern.test(normalized));
  if (alias) normalized = alias[1];
  return normalized
    .replace(/\.+$/u, '')
    .replace(/\b(?:part|parts|book|books|liber|libri|vol|volume)\s*[\w. -]+$/iu, '')
    .replace(/[_.-]+(?:\d+[a-z]?)(?:[-–]\d+[a-z]?)?$/iu, '')
    .replace(/\s+/g, ' ')
    .replace(/\.+$/u, '')
    .trim();
}

function formatWorkTitle(title, author = '') {
  if (normalizeTextAuthorIdentity(author) === 'publius ovidius naso') {
    const normalized = normalizeTextSearch(title).replace(/^ovid\s+/u, '');
    if (normalized === 'epistulae' || normalized === 'heroides') return 'Heroides';
    if (/^amor\d*$/u.test(normalized)) return 'Amores';
    if (/^artis\d*$/u.test(normalized)) return 'Ars Amatoria';
    if (/^fasti\d*$/u.test(normalized)) return 'Fasti';
  }
  return String(title)
    .replace(/^Ovid\s+/iu, '')
    .replace(/^Amor\d+$/iu, 'Amores')
    .replace(/^Artis\d+$/iu, 'Ars Amatoria')
    .replace(/^Fasti\d+$/iu, 'Fasti')
    .replace(/^Trist\d+$/iu, 'Tristia')
    .replace(/[_.-]+part\s*\.?\s*\d+(?:[._-].*)?$/iu, '')
    .replace(/[_.-]+\d+(?:[._-]\d+)*$/u, '')
    .replace(/_/g, ' ')
    .replace(/\s+/g, ' ')
    .trim() || title;
}

function selectPreferredWorkRecords(records, sourcePriority) {
  const ordered = records.slice().sort((left, right) =>
    sourcePriority(left.path) - sourcePriority(right.path)
    || String(left.volume).localeCompare(String(right.volume), 'en', { numeric: true })
    || left.path.localeCompare(right.path, 'ro'));
  const tiers = ordered.map(record => sourcePriority(record.path));
  const bestTier = Math.min(...tiers);
  return bestTier < 3
    ? ordered.filter(record => sourcePriority(record.path) === bestTier)
    : ordered;
}

function getTextVolumes(records) {
  const volumes = new Map();
  records.forEach(record => {
    const key = record.volume;
    if (!volumes.has(key)) {
      const label = `Volumul ${record.volume}`;
      volumes.set(key, { key, label, records: [] });
    }
    volumes.get(key).records.push(record);
  });
  return [...volumes.values()];
}

function getTextFavoriteKey(type, favorite) {
  return JSON.stringify([
    type,
    favorite.languageGroup,
    favorite.author,
    favorite.work || '',
    favorite.volumeKey || '',
    favorite.recordPath || '',
    favorite.chapterNumber || ''
  ]);
}

function createTextFavorite(type, details) {
  return {
    ...details,
    type,
    key: getTextFavoriteKey(type, details)
  };
}

function createTextChapterFavorite(record, chapter, volumeKey) {
  return createTextFavorite('chapter', {
    languageGroup: record.languageGroup,
    author: record.author,
    work: record.title,
    volumeKey,
    recordPath: record.path,
    chapterNumber: String(chapter.number),
    title: `Capitolul ${chapter.number}${chapter.heading ? ` — ${chapter.heading}` : ''}`
  });
}

function isValidTextFavorite(favorite) {
  if (!favorite || typeof favorite !== 'object' || Array.isArray(favorite)
    || !['author', 'work', 'volume', 'chapter'].includes(favorite.type)
    || !['gr', 'lat'].includes(favorite.languageGroup)
    || typeof favorite.author !== 'string' || !favorite.author.trim()
    || typeof favorite.title !== 'string' || !favorite.title.trim()) {
    return false;
  }

  if (favorite.type !== 'author' && (typeof favorite.work !== 'string' || !favorite.work.trim())) {
    return false;
  }
  if (['volume', 'chapter'].includes(favorite.type)
    && (typeof favorite.volumeKey !== 'string' || !favorite.volumeKey)) {
    return false;
  }
  if (favorite.type === 'chapter'
    && (typeof favorite.recordPath !== 'string' || !favorite.recordPath
      || typeof favorite.chapterNumber !== 'string' || !favorite.chapterNumber)) {
    return false;
  }

  return favorite.key === getTextFavoriteKey(favorite.type, favorite);
}

function loadTextFavorites() {
  try {
    const stored = localStorage.getItem(textFavoriteStorageKey);
    if (!stored) return [];
    const parsed = JSON.parse(stored);
    if (!Array.isArray(parsed)) {
      throw new TypeError('Lista textelor favorite salvată nu are formatul așteptat.');
    }
    return parsed.filter(isValidTextFavorite);
  } catch (error) {
    textFavoriteStorageError = error;
    console.error('Nu s-au putut încărca textele favorite.', error);
    return [];
  }
}

function saveTextFavorites() {
  try {
    localStorage.setItem(textFavoriteStorageKey, JSON.stringify(textFavorites));
    textFavoriteStorageError = null;
    return true;
  } catch (error) {
    textFavoriteStorageError = error;
    console.error('Nu s-au putut salva textele favorite.', error);
    return false;
  }
}

function isTextFavorite(favorite) {
  return textFavorites.some(item => item.key === favorite.key);
}

function updateTextFavoriteButton(button, favorite) {
  const active = isTextFavorite(favorite);
  button.textContent = active ? '★' : '☆';
  button.setAttribute('aria-pressed', String(active));
  button.setAttribute('aria-label', active
    ? `Elimină „${favorite.title}” din favorite`
    : `Adaugă „${favorite.title}” la favorite`);
  button.title = active ? 'Elimină din favorite' : 'Adaugă la favorite';
}

function createTextFavoriteButton(favorite) {
  const button = document.createElement('button');
  button.className = 'texts-browse-card-favorite';
  button.type = 'button';
  updateTextFavoriteButton(button, favorite);
  button.addEventListener('click', event => {
    event.stopPropagation();
    toggleTextFavorite(favorite, button);
  });
  return button;
}

function toggleTextFavorite(favorite, button = null) {
  const existingIndex = textFavorites.findIndex(item => item.key === favorite.key);
  if (existingIndex >= 0) textFavorites.splice(existingIndex, 1);
  else textFavorites.unshift(favorite);

  const saved = saveTextFavorites();
  if (button) updateTextFavoriteButton(button, favorite);
  if (showingTextFavoritesPage) renderTextFavoritesPage();
  else if ((favorite.type === 'author' && textNavigation.level === 'authors')
    || (favorite.type === 'work' && textNavigation.level === 'works')
    || (favorite.type === 'chapter' && textNavigation.level === 'chapters')) {
    renderTextBrowser();
  }

  setTextsSearchStatus(saved
    ? (existingIndex >= 0 ? 'Eliminat din favorite.' : 'Adăugat la favorite.')
    : 'Favoritele nu s-au putut salva pe acest dispozitiv.', saved ? '' : 'error');
}

function showTextCollections() {
  cancelTextNavigationLoad();
  textNavigation = { level: 'collections', languageGroup: '', author: '', work: '', volume: '' };
  activeTextChapter = null;
  pushTextBrowserHistoryState();
  renderTextBrowser();
}

function showTextAuthors(languageGroup) {
  cancelTextNavigationLoad();
  textNavigation = { level: 'authors', languageGroup, author: '', work: '', volume: '' };
  activeTextChapter = null;
  pushTextBrowserHistoryState();
  renderTextBrowser();
}

function showAuthorWorks(author) {
  cancelTextNavigationLoad();
  textNavigation = {
    level: 'works',
    languageGroup: textNavigation.languageGroup,
    author,
    work: '',
    volume: ''
  };
  activeTextChapter = null;
  setTextsSearchStatus('');
  pushTextBrowserHistoryState();
  renderTextBrowser();
}

async function showWorkVolumes(work) {
  const requestId = ++textNavigationLoadId;
  textNavigationLoading = true;
  const resolvedWork = getTextWorks(textNavigation.author, textNavigation.languageGroup)
    .find(item => normalizeWorkTitle(item.title) === normalizeWorkTitle(work));
  textNavigation.work = resolvedWork?.title || work;
  textNavigation.volume = '';
  textNavigation.level = 'volumes';
  activeTextChapter = null;
  pushTextBrowserHistoryState();
  renderTextBrowser();
  const workReferences = textCatalog.filter(entry =>
    entry.languageGroup === textNavigation.languageGroup
    && entry.author === textNavigation.author
    && entry.title === work
  );
  setTextsSearchStatus('Se încarcă capitolele operei…');
  const loadedRecords = await loadTextDocuments(workReferences);
  if (requestId !== textNavigationLoadId) return;
  textNavigationLoading = false;
  if (!loadedRecords.length) {
    renderTextBrowser();
    return;
  }

  const selectedWork = getTextWorks(textNavigation.author, textNavigation.languageGroup)
    .find(item => item.title === textNavigation.work);
  const volumes = getTextVolumes(selectedWork?.records || []);
  if (volumes.length === 1) {
    showVolumeChapters(volumes[0].key, true);
    return;
  }
  renderTextBrowser();
}

function showVolumeChapters(volumeKey, replaceHistory = false) {
  cancelTextNavigationLoad();
  textNavigation.volume = volumeKey;
  textNavigation.level = 'chapters';
  activeTextChapter = null;
  pushTextBrowserHistoryState(replaceHistory);
  renderTextBrowser();
}

function showTextChapter(record, chapter, replaceHistory = false) {
  cancelTextNavigationLoad();
  activeTextChapter = { record, chapter };
  textNavigation.level = 'chapter';
  pushTextBrowserHistoryState(replaceHistory);
  renderTextBrowser();
}

function cancelTextNavigationLoad() {
  textSearchRequestId += 1;
  textNavigationLoadId += 1;
  textNavigationLoading = false;
}

function goBackInTextHierarchy() {
  if (showingTextFavoritesPage) {
    showingTextFavoritesPage = false;
    renderTextsSearchResults(textsSearchInput.value);
    return;
  }

  if (textNavigation.level === 'authors') showTextCollections();
  else if (textNavigation.level === 'works') showTextAuthors(textNavigation.languageGroup);
  else if (textNavigation.level === 'volumes') showAuthorWorks(textNavigation.author);
  else if (textNavigation.level === 'chapters') {
    const records = getTextWorks(textNavigation.author, textNavigation.languageGroup)
      .find(work => work.title === textNavigation.work)?.records || [];
    if (getTextVolumes(records).length === 1) showAuthorWorks(textNavigation.author);
    else showWorkVolumes(textNavigation.work);
  } else if (textNavigation.level === 'chapter') {
    showVolumeChapters(textNavigation.volume);
  }
}

function getTextBrowserHistorySnapshot() {
  return {
    textNavigation: { ...textNavigation },
    activeChapter: activeTextChapter ? {
      recordPath: activeTextChapter.record.path,
      chapterNumber: String(activeTextChapter.chapter.number)
    } : null,
    showingTextFavoritesPage,
    showingSearchResults: !textsSearchResults.hidden && !showingTextFavoritesPage,
    searchQuery: textsSearchInput.value
  };
}

function pushTextBrowserHistoryState(replace = false) {
  if (window.location.hash !== '#texte') return;

  const currentState = window.history.state;
  const stateObject = currentState && typeof currentState === 'object' && !Array.isArray(currentState)
    ? currentState
    : {};
  const state = {
    ...stateObject,
    [TEXT_BROWSER_HISTORY_KEY]: getTextBrowserHistorySnapshot()
  };
  const method = replace ? 'replaceState' : 'pushState';
  window.history[method](state, '', window.location.href);
}

function initializeTextBrowserHistory() {
  if (window.location.hash !== '#texte') return;

  const snapshot = window.history.state?.[TEXT_BROWSER_HISTORY_KEY];
  if (snapshot) restoreTextBrowserHistoryState(snapshot);
  else pushTextBrowserHistoryState(true);
}

function restoreTextBrowserHistoryState(snapshot) {
  cancelTextNavigationLoad();
  const requestId = textNavigationLoadId;
  if (!snapshot?.textNavigation) {
    textNavigation = { level: 'collections', languageGroup: '', author: '', work: '', volume: '' };
    activeTextChapter = null;
    showingTextFavoritesPage = false;
    renderTextBrowser();
    pushTextBrowserHistoryState(true);
    return;
  }

  textNavigation = {
    level: 'collections',
    languageGroup: '',
    author: '',
    work: '',
    volume: '',
    ...snapshot.textNavigation
  };
  showingTextFavoritesPage = Boolean(snapshot.showingTextFavoritesPage);
  textsSearchInput.value = snapshot.searchQuery || '';
  activeTextChapter = null;

  if (showingTextFavoritesPage) {
    renderTextFavoritesPage();
    return;
  }
  if (snapshot.showingSearchResults) {
    renderTextsSearchResults(snapshot.searchQuery || '');
    return;
  }

  const chapter = snapshot.activeChapter;
  if (!chapter) {
    renderTextBrowser();
    return;
  }

  const activateChapter = record => {
    if (requestId !== textNavigationLoadId) return;
    const activeChapter = record?.chapters.find(item =>
      String(item.number) === chapter.chapterNumber
    );
    if (!record || !activeChapter) {
      textNavigationLoading = false;
      setTextsSearchStatus('Capitolul nu mai este disponibil în colecția de texte.', 'error');
      renderTextBrowser();
      return;
    }
    activeTextChapter = { record, chapter: activeChapter };
    textNavigationLoading = false;
    renderTextBrowser();
  };

  const cachedRecord = textDocumentCache.get(chapter.recordPath)
    || textDatabase.find(record => record.path === chapter.recordPath);
  if (cachedRecord) {
    activateChapter(cachedRecord);
    return;
  }

  textNavigationLoading = true;
  renderTextBrowser();
  void (async () => {
    if (!await loadTextCatalog()) {
      throw new Error('Catalogul textelor nu este disponibil.');
    }
    const reference = textCatalog.find(entry => entry.path === chapter.recordPath);
    if (!reference) {
      throw new Error('Documentul capitolului nu mai este disponibil în catalog.');
    }
    const records = await loadTextDocuments([reference]);
    if (requestId !== textNavigationLoadId) return;
    activateChapter(textDocumentCache.get(chapter.recordPath)
      || records.find(record => record.path === chapter.recordPath));
  })().catch(error => {
    if (requestId !== textNavigationLoadId) return;
    textNavigationLoading = false;
    console.error('Nu s-a putut restaura capitolul din istoricul de navigare.', error);
    setTextsSearchStatus('Capitolul nu s-a putut încărca. Înapoi și încearcă din nou.', 'error');
    renderTextBrowser();
  });
}

function navigateBackInTextBrowser() {
  if (window.location.hash === '#texte'
    && window.history.state?.[TEXT_BROWSER_HISTORY_KEY]
    && (showingTextFavoritesPage || textNavigation.level !== 'collections')) {
    window.history.back();
    return;
  }
  goBackInTextHierarchy();
}

window.addEventListener('popstate', event => {
  if (window.location.hash !== '#texte') return;
  restoreTextBrowserHistoryState(event.state?.[TEXT_BROWSER_HISTORY_KEY] || null);
});

function createTextBackButton(label, action) {
  const button = document.createElement('button');
  button.className = 'texts-back-button';
  button.type = 'button';
  button.textContent = `← ${label}`;
  button.addEventListener('click', action);
  return button;
}

function createTextChapterNavigation(chapters, currentIndex) {
  const navigation = document.createElement('nav');
  navigation.className = 'texts-chapter-navigation';
  navigation.setAttribute('aria-label', 'Navigare între capitolele volumului');

  const previousChapter = chapters[currentIndex - 1];
  const previousButton = document.createElement('button');
  previousButton.className = 'texts-chapter-nav-button';
  previousButton.type = 'button';
  previousButton.disabled = !previousChapter;
  previousButton.textContent = previousChapter
    ? `← Capitolul ${previousChapter.chapter.number}`
    : '← Anterior';
  previousButton.setAttribute('aria-label', previousChapter
    ? `Capitolul anterior, ${previousChapter.chapter.number}`
    : 'Nu există un capitol anterior în acest volum');
  if (previousChapter) {
    previousButton.addEventListener('click', () => {
      showTextChapter(previousChapter.record, previousChapter.chapter, true);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
  }

  const position = document.createElement('span');
  position.className = 'texts-chapter-position';
  position.textContent = currentIndex >= 0
    ? `Capitolul ${currentIndex + 1} din ${chapters.length}`
    : 'Capitol';

  const nextChapter = chapters[currentIndex + 1];
  const nextButton = document.createElement('button');
  nextButton.className = 'texts-chapter-nav-button';
  nextButton.type = 'button';
  nextButton.disabled = !nextChapter;
  nextButton.textContent = nextChapter
    ? `Capitolul ${nextChapter.chapter.number} →`
    : 'Următorul →';
  nextButton.setAttribute('aria-label', nextChapter
    ? `Capitolul următor, ${nextChapter.chapter.number}`
    : 'Nu există un capitol următor în acest volum');
  if (nextChapter) {
    nextButton.addEventListener('click', () => {
      showTextChapter(nextChapter.record, nextChapter.chapter, true);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
  }

  navigation.append(previousButton, position, nextButton);
  return navigation;
}

function renderTextBreadcrumbs() {
  textsBreadcrumbs.replaceChildren();
  const level = textNavigation.level;
  addTextBreadcrumb('Colecții', level === 'collections' ? null : showTextCollections);

  if (level === 'collections') return;
  const group = textLanguageGroups.find(item => item.id === textNavigation.languageGroup);
  if (!group) return;
  addTextBreadcrumb(group.label, level === 'authors'
    ? null
    : () => showTextAuthors(textNavigation.languageGroup));

  if (level === 'authors') return;
  const displayAuthor = getDisplayName(textNavigation.author, textNavigation.languageGroup === 'gr' ? 'grc' : 'lat');
  addTextBreadcrumb(displayAuthor, level === 'works'
    ? null
    : () => showAuthorWorks(textNavigation.author));

  if (level === 'works') return;
  const workRecords = getTextWorks(textNavigation.author, textNavigation.languageGroup)
    .find(work => work.title === textNavigation.work)?.records || [];
  const volumes = getTextVolumes(workRecords);
  const hasSingleVolume = volumes.length === 1;
  addTextBreadcrumb(textNavigation.work, level === 'volumes'
    ? null
    : hasSingleVolume
      ? () => showAuthorWorks(textNavigation.author)
      : () => showWorkVolumes(textNavigation.work));

  if (level === 'volumes') return;
  if (hasSingleVolume) {
    if (level === 'chapter' && activeTextChapter) {
      addTextBreadcrumb(`Capitolul ${activeTextChapter.chapter.number}`);
    }
    return;
  }
  const volume = volumes.find(item => item.key === textNavigation.volume);
  if (!volume) return;

  addTextBreadcrumb(volume.label, level === 'chapters'
    ? null
    : () => showVolumeChapters(volume.key));

  if (level === 'chapter' && activeTextChapter) {
    addTextBreadcrumb(`Capitolul ${activeTextChapter.chapter.number}`);
  }
}

function linkifyTextWords(container, languageGroup) {
  const tokenPattern = /[\p{L}\p{M}]+(?:[’'][\p{L}\p{M}]+)*|[^\p{L}\p{M}]+/gu;
  const originalText = container.textContent;
  container.replaceChildren();

  for (const match of originalText.matchAll(tokenPattern)) {
    const token = match[0];
    if (/^[\p{L}\p{M}]+(?:[’'][\p{L}\p{M}]+)*$/u.test(token)) {
      const word = document.createElement('span');
      word.className = 'text-word-link';
      word.setAttribute('role', 'button');
      word.tabIndex = 0;
      word.textContent = token;
      word.addEventListener('click', () => {
        openTextDictionaryWord(token, languageGroup);
      });
      word.addEventListener('keydown', event => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          openTextDictionaryWord(token, languageGroup);
        }
      });
      container.appendChild(word);
    } else {
      container.appendChild(document.createTextNode(token));
    }
  }
}

function renderTextChapter() {
  if (!activeTextChapter) {
    if (textNavigationLoading) {
      const loading = document.createElement('p');
      loading.className = 'texts-empty-state';
      loading.setAttribute('role', 'status');
      loading.textContent = 'Se încarcă capitolul…';
      textsChapterView.appendChild(loading);
    }
    return;
  }
  const { record, chapter } = activeTextChapter;
  const work = getTextWorks(record.author, record.languageGroup).find(item => item.title === record.title);
  const volume = getTextVolumes(work?.records || [])
    .find(item => item.key === textNavigation.volume);
  const chapters = (volume?.records || [])
    .flatMap(volumeRecord => volumeRecord.chapters.map(volumeChapter => ({
      record: volumeRecord,
      chapter: volumeChapter
    })))
    .sort((left, right) => left.chapter.number.localeCompare(right.chapter.number, 'ro', { numeric: true }));
  const currentIndex = chapters.findIndex(item =>
    item.record.path === record.path && item.chapter.number === chapter.number
  );
  const title = document.createElement('h2');
  title.textContent = chapter.heading || `Capitolul ${chapter.number}`;
  const heading = document.createElement('div');
  heading.className = 'texts-chapter-heading';
  heading.appendChild(createTextBackButton('Înapoi la capitole', navigateBackInTextBrowser));
  heading.appendChild(title);
  heading.appendChild(createTextFavoriteButton(
    createTextChapterFavorite(record, chapter, textNavigation.volume)
  ));
  const workTitle = document.createElement('p');
  workTitle.className = 'texts-chapter-meta';
  const displayAuthor = getDisplayName(record.author, record.languageGroup === 'grc' ? 'grc' : 'lat');
  workTitle.textContent = [record.title, displayAuthor, `Volumul ${record.volume}`]
    .filter(Boolean).join(' · ');
  const sourceLink = document.createElement('a');
  sourceLink.className = 'texts-source-link';
  sourceLink.href = getTextSourceUrl(record);
  sourceLink.target = '_blank';
  sourceLink.rel = 'noopener noreferrer';
  sourceLink.textContent = 'Sursa și licența ediției';
  textsChapterView.append(heading, workTitle, sourceLink);

  const chapterText = document.createElement('div');
  chapterText.className = 'texts-chapter-text';
  const renderedSegments = Array.isArray(chapter.segments) && chapter.segments.length
    ? chapter.segments
    : chapter.paragraphs.map(text => ({ text, label: '', references: [], search: '' }));
  let previousCompactReference = '';
  renderedSegments.forEach((segment, paragraphIndex) => {
    const paragraph = document.createElement('p');
    paragraph.className = 'texts-chapter-segment';
    const compactReference = segment.label ? getCompactTextReference(segment) : '';
    const showReference = compactReference && compactReference !== previousCompactReference;
    if (showReference) {
      const reference = document.createElement('span');
      reference.className = 'texts-segment-reference';
      const explicitVerse = segment.references?.find(item => item.key === 'verse');
      if (explicitVerse && /^\d+$/.test(explicitVerse.value) && Number(explicitVerse.value) % 5 === 0) {
        reference.classList.add('texts-segment-reference-major');
      }
      reference.textContent = compactReference;
      reference.title = `Reper: ${segment.label}`;
      paragraph.appendChild(reference);
      previousCompactReference = compactReference;
    } else {
      const spacer = document.createElement('span');
      spacer.className = 'texts-segment-reference-spacer';
      spacer.setAttribute('aria-hidden', 'true');
      paragraph.appendChild(spacer);
    }
    const text = document.createElement('span');
    text.className = 'texts-segment-text';
    text.textContent = segment.text;
    paragraph.appendChild(text);
    if (segment.label) {
      const cite = document.createElement('button');
      cite.className = 'texts-segment-cite';
      cite.type = 'button';
      cite.textContent = '⧉';
      cite.setAttribute('aria-label', `Copiază citarea pentru ${segment.label}`);
      cite.title = 'Copiază citarea';
      cite.addEventListener('click', async () => {
        const citation = `${record.author}, ${record.title}, ${segment.label} (${sourceLink.href}).`;
        try {
          await navigator.clipboard.writeText(citation);
          cite.textContent = '✓';
          window.setTimeout(() => { cite.textContent = '⧉'; }, 1200);
        } catch {
          setTextsSearchStatus('Citarea nu a putut fi copiată în clipboard.', 'error');
        }
      });
      paragraph.appendChild(cite);
    }
    if (activeTextChapter.searchParagraphIndex === paragraphIndex) {
      paragraph.classList.add('texts-search-hit');
    }
    linkifyTextWords(text, record.languageGroup);
    chapterText.appendChild(paragraph);
  });

  // Adauga controalele text-to-speech dacă browserul le suportă
  if (typeof tts !== 'undefined' && tts.isSupported()) {
    const fullChapterText = chapter.paragraphs.join('\n');
    const ttsContainer = document.createElement('div');
    addTTSControls(ttsContainer, fullChapterText, record.languageGroup);
    textsChapterView.append(ttsContainer, chapterText);
  } else {
    textsChapterView.appendChild(chapterText);
  }

  textsChapterView.appendChild(createTextChapterNavigation(chapters, currentIndex));
}

function renderTextBrowser() {
  const renderId = ++textDirectoryRenderId;
  if (showingTextFavoritesPage) {
    renderTextFavoritesPage();
    return;
  }

  textsBrowser.hidden = false;
  textsSearchResults.hidden = true;
  textsDirectoryList.replaceChildren();
  textsChapterView.replaceChildren();
  textsChapterView.hidden = textNavigation.level !== 'chapter';
  textsBreadcrumbs.hidden = textNavigation.level === 'collections';
  textsDirectoryHeading.hidden = textNavigation.level === 'collections' || textNavigation.level === 'chapter';
  textsBackButton.hidden = textNavigation.level === 'collections' || textNavigation.level === 'chapter';
  textsDailySection.hidden = textNavigation.level !== 'collections';
  textsBackButton.textContent = '← Înapoi';
  textsBackButton.setAttribute('aria-label', 'Înapoi la nivelul anterior');
  renderTextBreadcrumbs();

  if (textNavigation.level === 'collections') {
    textsDirectoryList.dataset.level = 'collections';
    textLanguageGroups.forEach(group => {
      const authors = new Set(textCatalog
        .filter(entry => entry.languageGroup === group.id)
        .map(entry => entry.author));
      const authorCount = authors.size;
      const documentCount = textCatalog.filter(entry => entry.languageGroup === group.id).length;
      const card = createTextBrowseCard(
        group.label,
        authorCount
          ? `${authorCount.toLocaleString('ro-RO')} ${authorCount === 1 ? 'autor' : 'autori'} · ${documentCount.toLocaleString('ro-RO')} documente`
          : group.description,
        () => showTextAuthors(group.id),
        { icon: group.icon }
      );
      card.classList.add('texts-collection-card');
      card.classList.add(`texts-collection-card-${group.id}`);
      textsDirectoryList.appendChild(card);
    });
    if (window.location.hash === '#texte') refreshTextHighlights();
    return;
  }

  textsDirectoryList.dataset.level = textNavigation.level;
  const group = textLanguageGroups.find(item => item.id === textNavigation.languageGroup);
  const groupRecords = textCatalog.filter(entry => entry.languageGroup === textNavigation.languageGroup);
  if (!group || !groupRecords.length) {
    textsDirectoryTitle.textContent = group ? group.label : 'Autori';
    const empty = document.createElement('p');
    empty.className = 'texts-empty-state';
    empty.textContent = group ? group.emptyMessage : 'Nu există încă texte în colecție.';
    textsDirectoryList.appendChild(empty);
    return;
  }

  if (textNavigation.level === 'authors') {
    textsDirectoryTitle.textContent = group.label;
    const authors = new Map();
    groupRecords.forEach(entry => {
      if (!authors.has(entry.author)) authors.set(entry.author, []);
      authors.get(entry.author).push(entry);
    });
    [...authors.entries()]
      .sort(([left], [right]) => {
        const leftFavorite = isTextFavorite(createTextFavorite('author', {
          languageGroup: textNavigation.languageGroup,
          author: left,
          title: left
        }));
        const rightFavorite = isTextFavorite(createTextFavorite('author', {
          languageGroup: textNavigation.languageGroup,
          author: right,
          title: right
        }));
        if (leftFavorite !== rightFavorite) return leftFavorite ? -1 : 1;
        return left.localeCompare(right, 'ro');
      })
      .forEach(([author, records]) => {
        const workCount = new Set(records.map(record => record.title)).size;
        const folderProfile = authorProfiles[records[0].path.split('/')[1]];
        const profile = folderProfile?.name === author
          ? folderProfile
          : Object.values(authorProfiles).find(item => item.name === author);
        const favorite = createTextFavorite('author', {
          languageGroup: textNavigation.languageGroup,
          author,
          title: author
        });
        const displayName = getDisplayName(author, textNavigation.languageGroup === 'gr' ? 'grc' : 'lat');
        const authorCard = createTextBrowseCard(
          displayName || 'Autor necunoscut',
          `${workCount.toLocaleString('ro-RO')} ${workCount === 1 ? 'operă' : 'opere'} · ${records.length.toLocaleString('ro-RO')} documente`,
          () => showAuthorWorks(author),
          {
            ...(profile ? {
              imageUrl: profile.image,
              alt: profile.alt,
              years: profile.years,
              icon: profile.image ? undefined : (profile.icon || '🏛️')
            } : {}),
            favorite
          }
        );
        authorCard.classList.add('texts-author-card');
        authorCard.dataset.author = profile?.name || author;
        textsDirectoryList.appendChild(authorCard);
      });
    return;
  }

  if (textNavigation.level === 'works') {
    const author = textNavigation.author;
    const languageGroup = textNavigation.languageGroup;
    const displayName = getDisplayName(author, languageGroup === 'gr' ? 'grc' : 'lat');
    textsDirectoryTitle.textContent = `Opere — ${displayName}`;
    const profile = authorProfiles[textNavigation.author === 'Julius Caesar'
      ? 'Caesar'
      : Object.keys(authorProfiles).find(key =>
        authorProfiles[key].name === textNavigation.author
          || authorProfiles[key].name.includes(textNavigation.author)
          || textNavigation.author.includes(authorProfiles[key].name))]
      || authorProfiles[textNavigation.author];
    if (profile) {
      const profileCard = document.createElement('article');
      profileCard.className = 'texts-author-profile';
      profileCard.dataset.author = textNavigation.author;

      if (profile.image) {
        const image = document.createElement('img');
        image.className = 'texts-author-profile-image';
        image.src = profile.image;
        image.alt = profile.alt || profile.name;
        image.loading = 'lazy';
        image.decoding = 'async';
        image.crossOrigin = 'anonymous';
        image.addEventListener('error', () => {
          const fallback = document.createElement('div');
          fallback.className = 'texts-author-profile-icon';
          fallback.setAttribute('aria-label', 'Imagine indisponibilă');
          fallback.textContent = '🏛️';
          image.replaceWith(fallback);
        }, { once: true });
        profileCard.appendChild(image);
      } else {
        const icon = document.createElement('div');
        icon.className = 'texts-author-profile-icon';
        icon.setAttribute('aria-hidden', 'true');
        icon.textContent = profile.icon || '🏛️';
        profileCard.appendChild(icon);
      }

      const copy = document.createElement('div');
      copy.className = 'texts-author-profile-copy';
      const name = document.createElement('h3');
      name.textContent = displayName || profile.name;
      copy.appendChild(name);
      if (profile.years) {
        const years = document.createElement('p');
        years.className = 'texts-author-profile-years';
        years.textContent = profile.years;
        copy.appendChild(years);
      }
      if (profile.description) {
        const description = document.createElement('p');
        description.className = 'texts-author-profile-description';
        description.textContent = profile.description;
        copy.appendChild(description);
      }
      profileCard.appendChild(copy);

      if (profile.description && typeof tts !== 'undefined' && tts.isSupported()) {
        const ttsContainer = document.createElement('div');
        ttsContainer.className = 'texts-author-tts-container';
        const textLanguage = textNavigation.languageGroup === 'gr' ? 'grc' : 'lat';
        addTTSControls(ttsContainer, profile.description, textLanguage);
        profileCard.appendChild(ttsContainer);
      }
      textsDirectoryList.appendChild(profileCard);
    }
    const works = getTextWorks(author, textNavigation.languageGroup);
    const workCards = document.createDocumentFragment();
    works.forEach(work => {
      const volumes = getTextVolumes(work.records);
      const chapterCount = work.records.reduce((count, record) => count + record.chapters.length, 0);
      const chaptersLoaded = work.records.every(record => record.chapters.length > 0);
      const detail = [
        work.records[0].language,
        chaptersLoaded
          ? `${chapterCount} ${chapterCount === 1 ? 'capitol' : 'capitole'}`
          : volumes.length > 1
            ? `${volumes.length} volume · deschide pentru capitole`
            : 'Deschide pentru capitole'
      ].filter(Boolean).join(' · ');
      workCards.appendChild(createTextBrowseCard(
        work.title,
        detail,
        () => showWorkVolumes(work.title),
        {
          favorite: createTextFavorite('work', {
            languageGroup: textNavigation.languageGroup,
            author: textNavigation.author,
            work: work.title,
            title: work.title
          }),
          preload: () => prefetchTextWork(languageGroup, author, work.title)
        }
      ));
    });
    textsDirectoryList.appendChild(workCards);
    const firstWork = works[0];
    if (firstWork && window.matchMedia('(pointer: coarse)').matches) {
      const preloadFirstWork = () => {
        if (textNavigation.level === 'works'
          && textNavigation.author === author
          && textNavigation.languageGroup === languageGroup
          && !showingTextFavoritesPage) {
          prefetchTextWork(languageGroup, author, firstWork.title);
        }
      };
      if (typeof window.requestIdleCallback === 'function') {
        window.requestIdleCallback(preloadFirstWork, { timeout: 1000 });
      } else {
        window.setTimeout(preloadFirstWork, 250);
      }
    }
    return;
  }

  const workRecords = getTextWorks(textNavigation.author, textNavigation.languageGroup)
    .find(work => work.title === textNavigation.work)?.records || [];
  const volumes = getTextVolumes(workRecords);

  if (textNavigation.level === 'volumes') {
    textsDirectoryTitle.textContent = `Volume — ${textNavigation.work}`;
    if (textNavigationLoading) {
      const loadingMessage = document.createElement('p');
      loadingMessage.className = 'texts-empty-state';
      loadingMessage.setAttribute('role', 'status');
      loadingMessage.textContent = 'Se încarcă capitolele operei…';
      textsDirectoryList.appendChild(loadingMessage);
      return;
    }
    if (!volumes.some(item => item.records.some(record => record.chapters.length))) {
      const empty = document.createElement('p');
      empty.className = 'texts-empty-state';
      empty.textContent = 'Capitolele operei nu s-au putut încărca. Înapoi și încearcă din nou.';
      textsDirectoryList.appendChild(empty);
      return;
    }
    volumes.forEach(volume => {
      const chapterCount = volume.records.reduce((count, record) => count + record.chapters.length, 0);
      textsDirectoryList.appendChild(createTextBrowseCard(
        volume.label,
        `${chapterCount} ${chapterCount === 1 ? 'capitol' : 'capitole'}`,
        () => showVolumeChapters(volume.key),
        {
          favorite: createTextFavorite('volume', {
            languageGroup: textNavigation.languageGroup,
            author: textNavigation.author,
            work: textNavigation.work,
            volumeKey: volume.key,
            title: volume.label
          })
        }
      ));
    });
    return;
  }

  const volume = volumes.find(item => item.key === textNavigation.volume);
  if (!volume) {
    showTextAuthors(textNavigation.languageGroup);
    return;
  }

  if (textNavigation.level === 'chapters') {
    textsDirectoryTitle.textContent = `Capitole — ${volumes.length === 1 ? textNavigation.work : volume.label}`;
    const chapters = volume.records
      .flatMap(record => record.chapters.map(chapter => {
        const favorite = createTextChapterFavorite(record, chapter, textNavigation.volume);
        return {
          record,
          chapter,
          favorite,
          isFavorite: isTextFavorite(favorite)
        };
      }))
      .sort((left, right) => {
        if (left.isFavorite !== right.isFavorite) return left.isFavorite ? -1 : 1;
        return left.chapter.number.localeCompare(right.chapter.number, 'ro', { numeric: true });
      });
    let nextChapterIndex = 0;
    const renderChapterBatch = () => {
      if (renderId !== textDirectoryRenderId
        || textNavigation.level !== 'chapters'
        || showingTextFavoritesPage) return;

      const fragment = document.createDocumentFragment();
      const batch = chapters.slice(nextChapterIndex, nextChapterIndex + TEXT_CHAPTER_RENDER_BATCH_SIZE);
      batch.forEach(({ record, chapter, favorite }) => {
        const detail = chapter.heading || chapter.text.slice(0, 100);
        fragment.appendChild(createTextBrowseCard(
          `Capitolul ${chapter.number}`,
          detail,
          () => showTextChapter(record, chapter),
          { favorite }
        ));
      });
      textsDirectoryList.appendChild(fragment);
      nextChapterIndex += batch.length;
      if (nextChapterIndex < chapters.length) {
        requestAnimationFrame(renderChapterBatch);
      }
    };
    renderChapterBatch();
    return;
  }

  renderTextChapter();
}

function renderTextFavoritesPage() {
  textsBrowser.hidden = false;
  textsSearchResults.hidden = true;
  textsDailySection.hidden = true;
  textsDirectoryList.replaceChildren();
  textsChapterView.replaceChildren();
  textsChapterView.hidden = true;
  textsBreadcrumbs.hidden = true;
  textsDirectoryHeading.hidden = false;
  textsDirectoryTitle.textContent = 'Favorite în texte';
  textsBackButton.hidden = false;
  textsBackButton.textContent = '← Înapoi la texte';
  textsBackButton.setAttribute('aria-label', 'Înapoi la texte');

  if (textFavoriteStorageError) {
    const warning = document.createElement('p');
    warning.className = 'favorites-error';
    warning.setAttribute('role', 'status');
    warning.textContent = 'Lista favoritelor nu poate fi accesată pe acest dispozitiv.';
    textsDirectoryList.appendChild(warning);
  }

  const visibleFavorites = textFavorites.filter(favorite => favorite.type !== 'author');
  if (!visibleFavorites.length) {
    const empty = document.createElement('p');
    empty.className = 'favorite-empty';
    empty.textContent = 'Nu ai adăugat încă opere, volume sau capitole la favorite.';
    textsDirectoryList.appendChild(empty);
    return;
  }

  const authorGroups = new Map();
  visibleFavorites.forEach(favorite => {
    const authorKey = JSON.stringify([favorite.languageGroup, favorite.author]);
    if (!authorGroups.has(authorKey)) {
      authorGroups.set(authorKey, {
        author: favorite.author,
        languageGroup: favorite.languageGroup,
        works: new Map()
      });
    }

    const authorGroup = authorGroups.get(authorKey);
    if (!authorGroup.works.has(favorite.work)) {
      authorGroup.works.set(favorite.work, {
        title: favorite.work,
        favorites: []
      });
    }
    authorGroup.works.get(favorite.work).favorites.push(favorite);
  });

  const authorCollator = new Intl.Collator('ro', { sensitivity: 'base' });
  const favoritesContent = document.createDocumentFragment();
  [...authorGroups.values()]
    .sort((left, right) =>
      authorCollator.compare(left.author, right.author)
      || left.languageGroup.localeCompare(right.languageGroup)
    )
    .forEach(authorGroup => {
      const authorSection = document.createElement('section');
      authorSection.className = 'texts-favorites-author-group';
      const authorHeading = document.createElement('h3');
      authorHeading.className = 'texts-favorites-author-title';
      const displayAuthor = getDisplayName(authorGroup.author, authorGroup.languageGroup === 'gr' ? 'grc' : 'lat');
      authorHeading.textContent = displayAuthor || authorGroup.author;
      authorSection.appendChild(authorHeading);

      const workList = document.createElement('div');
      workList.className = 'texts-favorites-work-list';
      const workCollator = new Intl.Collator(
        authorGroup.languageGroup === 'gr' ? 'el' : 'en',
        { sensitivity: 'base', numeric: true }
      );
      [...authorGroup.works.values()]
        .sort((left, right) => workCollator.compare(left.title, right.title))
        .forEach(workGroup => {
          const workSection = document.createElement('section');
          workSection.className = 'texts-favorites-work-group';

          const workHeading = document.createElement('div');
          workHeading.className = 'texts-favorites-work-heading';
          const workFavorite = workGroup.favorites.find(favorite => favorite.type === 'work')
            || createTextFavorite('work', {
              languageGroup: authorGroup.languageGroup,
              author: authorGroup.author,
              work: workGroup.title,
              title: workGroup.title
            });
          const openWorkButton = document.createElement('button');
          openWorkButton.className = 'texts-favorites-work-open';
          openWorkButton.type = 'button';
          openWorkButton.textContent = workGroup.title;
          openWorkButton.setAttribute('aria-label', `Deschide opera „${workGroup.title}”`);
          openWorkButton.addEventListener('click', () => openTextFavorite(workFavorite));
          workHeading.append(openWorkButton, createTextFavoriteButton(workFavorite));
          workSection.appendChild(workHeading);

          const itemList = document.createElement('div');
          itemList.className = 'texts-favorites-items';
          const favorites = workGroup.favorites;
          const volumeFavorites = favorites
            .filter(favorite => favorite.type === 'volume')
            .sort((left, right) => left.volumeKey.localeCompare(right.volumeKey, 'ro', { numeric: true }));
          const chapterFavorites = favorites
            .filter(favorite => favorite.type === 'chapter')
            .sort((left, right) =>
              left.volumeKey.localeCompare(right.volumeKey, 'ro', { numeric: true })
              || left.chapterNumber.localeCompare(right.chapterNumber, 'ro', { numeric: true })
            );
          [...volumeFavorites, ...chapterFavorites].forEach(favorite => {
            const detail = favorite.type === 'volume'
              ? 'Volum favorit'
              : `Capitol favorit · Volumul ${favorite.volumeKey}`;
            itemList.appendChild(createTextBrowseCard(
              favorite.title,
              detail,
              () => openTextFavorite(favorite),
              { favorite }
            ));
          });
          if (itemList.childElementCount) workSection.appendChild(itemList);
          workList.appendChild(workSection);
        });

      authorSection.appendChild(workList);
      favoritesContent.appendChild(authorSection);
    });
  textsDirectoryList.appendChild(favoritesContent);
}

async function openTextFavorite(favorite) {
  cancelTextNavigationLoad();
  showingTextFavoritesPage = false;
  navigateToSitePage('texts');
  setTextsSearchStatus('Se încarcă textele…');
  if (!await loadTextCatalog()) {
    showingTextFavoritesPage = true;
    renderTextFavoritesPage();
    return;
  }
  const workReferences = textCatalog.filter(entry =>
    entry.languageGroup === favorite.languageGroup
    && entry.author === favorite.author
    && normalizeWorkTitle(entry.title) === normalizeWorkTitle(favorite.work)
  );
  const loadedRecords = await loadTextDocuments(workReferences);
  if (!loadedRecords.length) {
    showingTextFavoritesPage = true;
    renderTextFavoritesPage();
    return;
  }

  const work = getTextWorks(favorite.author, favorite.languageGroup)
    .find(item => item.title === favorite.work);
  if (!work) {
    showingTextFavoritesPage = true;
    renderTextFavoritesPage();
    setTextsSearchStatus('Favoritul nu mai este disponibil în colecția de texte.', 'error');
    return;
  }

  textNavigation = {
    level: 'works',
    languageGroup: favorite.languageGroup,
    author: favorite.author,
    work: '',
    volume: ''
  };
  activeTextChapter = null;
  if (favorite.type === 'work') {
    showWorkVolumes(favorite.work);
    return;
  }

  showWorkVolumes(favorite.work);
  const volume = getTextVolumes(work.records).find(item => item.key === favorite.volumeKey);
  if (!volume) {
    showingTextFavoritesPage = true;
    renderTextFavoritesPage();
    setTextsSearchStatus('Favoritul nu mai este disponibil în colecția de texte.', 'error');
    return;
  }
  if (favorite.type === 'volume') {
    showVolumeChapters(volume.key);
    return;
  }

  const record = volume.records.find(item => item.path === favorite.recordPath);
  const chapter = record?.chapters.find(item => String(item.number) === favorite.chapterNumber);
  if (!record || !chapter) {
    showingTextFavoritesPage = true;
    renderTextFavoritesPage();
    setTextsSearchStatus('Favoritul nu mai este disponibil în colecția de texte.', 'error');
    return;
  }
  showVolumeChapters(volume.key);
  showTextChapter(record, chapter);
}

async function updateTextAutocomplete(query) {
  const normalizedQuery = normalizeTextSearch(query);
  textsAutocompleteList.replaceChildren();
  const selectedAuthor = getSelectedTextAuthor();
  if (!normalizedQuery) {
    textsAutocomplete.classList.remove('active');
    return;
  }

  if (!textCatalogLoaded) {
    await loadTextCatalog();
  }
  if (textsSearchInput.value !== query) return;

  const suggestions = [
    ...(!selectedAuthor ? textCatalogSearchIndex.authors.filter(item =>
      item.searchKeys.some(searchKey => matchesCatalogSearch(searchKey, normalizedQuery))
    ).map(item => ({ ...item, type: 'author' })) : []),
    ...textCatalogSearchIndex.works.filter(item =>
      matchesCatalogSearch(item.searchKey, normalizedQuery)
      && (!selectedAuthor
        || (item.languageGroup === selectedAuthor.languageGroup
          && normalizeTextSearch(item.author) === normalizeTextSearch(selectedAuthor.author)))
    ).map(item => ({ ...item, type: 'work' }))
  ].sort((left, right) => {
    const leftExact = normalizeTextSearch(left.label) === normalizedQuery;
    const rightExact = normalizeTextSearch(right.label) === normalizedQuery;
    if (leftExact !== rightExact) return leftExact ? -1 : 1;
    if (left.type !== right.type) return left.type === 'author' ? -1 : 1;
    return left.label.localeCompare(right.label, 'ro');
  });

  const visibleSuggestions = suggestions.slice(0, 5);
  if (!visibleSuggestions.length) {
    textsAutocomplete.classList.remove('active');
    return;
  }

  textsAutocompleteTitle.textContent = `Recomandări pentru „${query.trim()}” (${visibleSuggestions.length})`;
  visibleSuggestions.forEach(suggestion => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'texts-autocomplete-item';
    const copy = document.createElement('span');
    copy.className = 'texts-autocomplete-copy';
    const icon = document.createElement('span');
    icon.className = `texts-autocomplete-icon texts-autocomplete-icon-${suggestion.type}`;
    icon.setAttribute('aria-hidden', 'true');
    icon.textContent = suggestion.type === 'author' ? '👤' : '📖';
    const label = document.createElement('span');
    label.className = 'texts-autocomplete-label';
    label.textContent = suggestion.label;
    copy.appendChild(label);
    if (suggestion.type === 'work' && suggestion.author) {
      const author = document.createElement('span');
      author.className = 'texts-autocomplete-author';
      author.textContent = suggestion.author;
      copy.appendChild(author);
    } else if (suggestion.type === 'author') {
      const detail = document.createElement('span');
      detail.className = 'texts-autocomplete-author';
      detail.textContent = `${suggestion.workCount} ${suggestion.workCount === 1 ? 'operă' : 'opere'} · ${suggestion.languageGroup === 'gr' ? 'Greacă' : 'Latină'}`;
      copy.appendChild(detail);
    }
    const type = document.createElement('span');
    type.className = 'texts-autocomplete-type';
    type.textContent = suggestion.type === 'author' ? 'Autor' : 'Operă';
    button.append(icon, copy, type);
    button.addEventListener('click', () => openTextSuggestion(suggestion));
    textsAutocompleteList.appendChild(button);
  });
  textsAutocomplete.classList.add('active');
}

function normalizeTextAuthorIdentity(author) {
  return normalizeTextSearch(author).replace(/\s+/g, ' ');
}

function unifyTextCatalogAuthors() {
  const canonicalAuthors = new Map();
  textCatalog.forEach(entry => {
    if (!entry.author) return;
    let canonicalDisplay = getCanonicalAuthor(entry.author, entry.languageGroup);
    if (entry.languageGroup === 'lat'
      && entry.author === 'Seneca'
      && entry.path.startsWith('texte_latina/5_latin_library_txt/')
      && /(?:^|\\.)(?:contr\\d*|suasoriae|fragmenta)$/i.test(entry.path.replace(/\.json$/i, ''))) {
      canonicalDisplay = 'Marcus Annaeus Seneca (Seneca Maior)';
    }
    entry.author = canonicalDisplay;
    const key = `${entry.languageGroup}\0${normalizeTextAuthorIdentity(entry.author)}`;
    const displayAuthor = canonicalAuthors.get(key);
    if (!displayAuthor) canonicalAuthors.set(key, entry.author);
    else entry.author = displayAuthor;
  });
}

function getSelectedTextAuthor() {
  const latinAuthorDisplay = textsLatinAuthorFilter?.value.trim() || '';
  const greekAuthorDisplay = textsGreekAuthorFilter?.value.trim() || '';
  
  // Use internal value if available (original English name), otherwise use display name
  const latinAuthor = latinAuthorDisplay
    ? resolveTextAuthor(latinAuthorDisplay, 'lat') || latinAuthorDisplay
    : '';
  const greekAuthor = greekAuthorDisplay
    ? resolveTextAuthor(greekAuthorDisplay, 'gr') || greekAuthorDisplay
    : '';
  
  const languageGroup = latinAuthor ? 'lat' : greekAuthor ? 'gr' : '';
  const author = latinAuthor || greekAuthor;
  if (!author) return null;

  const selectedEntry = textCatalog.find(entry =>
    entry.languageGroup === languageGroup
    && normalizeTextSearch(entry.author) === normalizeTextSearch(author)
  );
  return selectedEntry ? { author: selectedEntry.author, languageGroup } : null;
}

function populateTextSearchFilters() {
  if (!textsLatinAuthorFilter || !textsGreekAuthorFilter || !textsWorkFilter) return;

  const latinAuthors = [...new Set(textCatalog
    .filter(entry => entry.languageGroup === 'lat')
    .map(entry => entry.author)
    .filter(Boolean))]
    .sort((left, right) => left.localeCompare(right, 'ro'));
  const greekAuthors = [...new Set(textCatalog
    .filter(entry => entry.languageGroup === 'gr')
    .map(entry => entry.author)
    .filter(Boolean))]
    .sort((left, right) => left.localeCompare(right, 'ro'));

  setupTextFilterAutocomplete(
    textsLatinAuthorFilter,
    'textsLatinAuthors',
    () => latinAuthors,
    'lat'
  );
  setupTextFilterAutocomplete(
    textsGreekAuthorFilter,
    'textsGreekAuthors',
    () => greekAuthors,
    'gr'
  );
  populateTextWorkFilter();
}

function populateTextWorkFilter() {
  if (!textsWorkFilter) return;
  const selectedAuthor = getSelectedTextAuthor();

  const works = [...new Set(textCatalog
    .filter(entry => selectedAuthor
      && entry.languageGroup === selectedAuthor.languageGroup
      && normalizeTextSearch(entry.author) === normalizeTextSearch(selectedAuthor.author))
    .map(entry => entry.title)
    .filter(Boolean))]
    .sort((left, right) => left.localeCompare(right, 'ro'));
  textsWorkFilter.disabled = !selectedAuthor;
  textsWorkFilter.placeholder = selectedAuthor ? 'Scrie opera dorită' : 'Alege mai întâi un autor';
  const workList = document.getElementById('textsWorkOptions');
  const workToggle = workList?.parentElement?.querySelector('.texts-filter-toggle');
  if (workToggle) {
    workToggle.disabled = !selectedAuthor;
    workToggle.setAttribute('aria-disabled', String(!selectedAuthor));
  }
  if (!selectedAuthor && workList) {
    workList.hidden = true;
    workList.replaceChildren();
  }
  setupTextFilterAutocomplete(textsWorkFilter, 'textsWorkOptions', () => works);
}

function setupTextFilterAutocomplete(input, listId, getOptions, authorLanguage = null) {
  const list = document.getElementById(listId);
  if (!input || !list) return;

  const renderOptions = () => {
    if (!authorLanguage && !getSelectedTextAuthor()) return;
    textsAutocomplete.classList.remove('active');
    document.querySelectorAll('.texts-filter-list').forEach(otherList => {
      if (otherList !== list) {
        otherList.hidden = true;
        const otherToggle = otherList.parentElement?.querySelector('.texts-filter-toggle');
        if (otherToggle) {
          otherToggle.textContent = '⌃';
          otherToggle.setAttribute('aria-expanded', 'false');
        }
      }
    });
    const query = normalizeTextSearch(input.value);
    const options = getOptions().filter(option =>
      !query || (authorLanguage
        ? matchesAuthorName(option, input.value, authorLanguage)
        : normalizeTextSearch(option).includes(query))
    ).slice(0, 12);
    list.replaceChildren();
    options.forEach((option, index) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'texts-filter-option';
      button.textContent = option;
      button.setAttribute('role', 'option');
      button.addEventListener('mousedown', event => event.preventDefault());
      button.addEventListener('click', () => {
        invalidateTextSearchView();
        input.value = option;
        list.hidden = true;
        const toggle = list.parentElement?.querySelector('.texts-filter-toggle');
        if (toggle) {
          toggle.textContent = '⌃';
          toggle.setAttribute('aria-expanded', 'false');
        }
        if (authorLanguage) {
          const isLatin = input === textsLatinAuthorFilter;
          if (isLatin) {
            textsGreekAuthorFilter.value = '';
            textsGreekAuthorFilter.removeAttribute('data-internal-value');
          } else {
            textsLatinAuthorFilter.value = '';
            textsLatinAuthorFilter.removeAttribute('data-internal-value');
          }
          textsWorkFilter.value = '';
          populateTextWorkFilter();
          updateTextAutocomplete(textsSearchInput.value);
        }
        input.dispatchEvent(new Event('change', { bubbles: true }));
      });
      list.appendChild(button);
    });
    list.hidden = options.length === 0;
    const toggle = list.parentElement?.querySelector('.texts-filter-toggle');
    if (toggle) {
      toggle.textContent = list.hidden ? '⌃' : '⌄';
      toggle.setAttribute('aria-expanded', String(!list.hidden));
    }
  };

  input.onfocus = renderOptions;
  input.oninput = () => {
    input.removeAttribute('data-internal-value');
    if (authorLanguage) {
      textsWorkFilter.value = '';
      populateTextWorkFilter();
    }
    renderOptions();
  };
  input.onblur = () => {
    window.setTimeout(() => {
      if (document.activeElement === input) return;
      list.hidden = true;
      const toggle = list.parentElement?.querySelector('.texts-filter-toggle');
      if (toggle) {
        toggle.textContent = '⌃';
        toggle.setAttribute('aria-expanded', 'false');
      }
    }, 120);
  };
  input.onkeydown = event => {
    if (event.key === 'Escape') {
      list.hidden = true;
      const toggle = list.parentElement?.querySelector('.texts-filter-toggle');
      if (toggle) {
        toggle.textContent = '⌃';
        toggle.setAttribute('aria-expanded', 'false');
      }
    }
    if (event.key === 'Enter' && !list.hidden) {
      const firstOption = list.querySelector('.texts-filter-option');
      if (firstOption) {
        event.preventDefault();
        firstOption.click();
      }
    }
  };
}

function openTextSuggestion(suggestion) {
  textsAutocomplete.classList.remove('active');
  textsSearchInput.value = suggestion.label;
  textNavigation = {
    level: suggestion.type === 'author' ? 'works' : 'volumes',
    languageGroup: suggestion.languageGroup,
    author: suggestion.author || suggestion.label,
    work: suggestion.type === 'work' ? suggestion.label : '',
    volume: ''
  };
  activeTextChapter = null;
  if (suggestion.type === 'author') showAuthorWorks(suggestion.label);
  else showWorkVolumes(suggestion.label);
}

function buildTextCatalogSearchIndex() {
  const authors = new Map();
  const works = new Map();
  textCatalog.forEach(entry => {
    const author = entry.author?.trim();
    const title = entry.title?.trim();
    if (author) {
      const key = `${entry.languageGroup}\0${author}`;
      const current = authors.get(key) || {
        label: author,
        languageGroup: entry.languageGroup,
        searchKeys: getAuthorNameAliases(author, entry.languageGroup).map(normalizeTextSearch),
        works: new Set()
      };
      if (title) current.works.add(title);
      authors.set(key, current);
    }

    if (author && title) {
      const key = `${entry.languageGroup}\0${author}\0${title}`;
      if (!works.has(key)) {
        works.set(key, {
          label: title,
          author,
          languageGroup: entry.languageGroup,
          searchKey: normalizeTextSearch(title)
        });
      }
    }
  });
  textCatalogSearchIndex = {
    authors: [...authors.values()].map(item => ({
      label: item.label,
      languageGroup: item.languageGroup,
      searchKeys: item.searchKeys,
      workCount: item.works.size
    })),
    works: [...works.values()]
  };
}

function openTextSearchMatch(entry, match, query) {
  cancelTextNavigationLoad();
  textNavigation = {
    level: 'chapter',
    languageGroup: entry.languageGroup,
    author: entry.author,
    work: entry.title,
    volume: String(entry.volume)
  };
  activeTextChapter = {
    record: entry,
    chapter: match.chapter,
    searchQuery: query,
    searchParagraphIndex: match.paragraphIndex
  };
  showingTextFavoritesPage = false;
  textsSearchResults.hidden = true;
  textsBrowser.hidden = false;
  pushTextBrowserHistoryState();
  renderTextBrowser();
  window.setTimeout(() => {
    const hit = textsChapterView.querySelector('.texts-search-hit');
    hit?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, 50);
}

function openTextDocumentFromResult(entry, query) {
  const variants = getTextSearchVariants(query, entry.languageGroup);
  let selectedChapter = entry.chapters[0] || null;
  let selectedParagraphIndex = 0;

  if (variants.length) {
    let found = false;
    entry.chapters.forEach(chapter => {
      if (found) return;
      chapter.paragraphs.forEach((paragraph, paragraphIndex) => {
        if (!found && variants.some(variant => normalizeTextSearch(paragraph).includes(variant))) {
          selectedChapter = chapter;
          selectedParagraphIndex = paragraphIndex;
          found = true;
        }
      });
    });
  }

  if (!selectedChapter) return;
  openTextSearchMatch(entry, {
    chapter: selectedChapter,
    paragraph: selectedChapter.paragraphs[selectedParagraphIndex] || '',
    paragraphIndex: selectedParagraphIndex
  }, query);
}

async function renderTextsSearchResults(query) {
  cancelTextNavigationLoad();
  const requestId = ++textSearchRequestId;
  const requestedQuery = String(query ?? '');
  textsSearchResults.replaceChildren();
  textsAutocomplete.classList.remove('active');
  activeTextChapter = null;
  if (showingTextFavoritesPage) {
    renderTextFavoritesPage();
    setTextsSearchStatus('');
    return;
  }

  const normalizedQuery = normalizeTextSearch(requestedQuery);

  if (!normalizedQuery) {
    renderTextBrowser();
    setTextsSearchStatus('');
    return;
  }

  if (!textCatalogLoaded && !await loadTextCatalog()) return;
  const selectedAuthor = getSelectedTextAuthor();
  const exactAuthor = textCatalogSearchIndex.authors.find(item =>
    item.searchKeys.includes(normalizedQuery)
      && (!selectedAuthor
        || (item.languageGroup === selectedAuthor.languageGroup
          && normalizeTextSearch(item.author || item.label) === normalizeTextSearch(selectedAuthor.author)))
  );
  if (exactAuthor) {
    openTextSuggestion({ ...exactAuthor, type: 'author' });
    setTextsSearchStatus('');
    return;
  }
  const exactWorks = textCatalogSearchIndex.works.filter(item =>
    normalizeTextSearch(item.label) === normalizedQuery
  );
  const exactWork = exactWorks.length === 1 ? exactWorks[0] : exactWorks.find(item =>
    selectedAuthor
      && item.languageGroup === selectedAuthor.languageGroup
      && normalizeTextSearch(item.author) === normalizeTextSearch(selectedAuthor.author)
  );
  if (exactWork) {
    openTextSuggestion({ ...exactWork, type: 'work' });
    setTextsSearchStatus('');
    return;
  }

  const wordCount = getTextSearchWordCount(requestedQuery);
  const referenceSearch = isTextReferenceQuery(requestedQuery);
  const isPhraseSearch = referenceSearch || wordCount >= 4;

  textsBrowser.hidden = true;
  textsSearchResults.hidden = false;
  if (!isPhraseSearch) {
    const catalogMatches = [
      ...textCatalogSearchIndex.authors
        .filter(item => item.searchKeys.some(searchKey =>
          matchesCatalogSearch(searchKey, normalizedQuery)
        ))
        .map(item => ({ ...item, type: 'author' })),
      ...textCatalogSearchIndex.works
        .filter(item => matchesCatalogSearch(item.searchKey, normalizedQuery))
        .map(item => ({ ...item, type: 'work' }))
    ].slice(0, 30);
    catalogMatches.forEach(suggestion => {
      const card = document.createElement('article');
      card.className = 'texts-result-card texts-catalog-result';
      const type = document.createElement('p');
      type.className = 'texts-result-location';
      type.textContent = suggestion.type === 'author'
        ? `Autor · ${suggestion.workCount} opere · ${suggestion.languageGroup === 'gr' ? 'Greacă' : 'Latină'}`
        : `Operă · ${suggestion.author}`;
      const title = document.createElement('h2');
      title.textContent = suggestion.label;
      const open = document.createElement('button');
      open.type = 'button';
      open.className = 'texts-result-open';
      open.textContent = suggestion.type === 'author' ? 'Deschide autorul' : 'Deschide opera';
      open.addEventListener('click', () => openTextSuggestion(suggestion));
      card.append(type, title, open);
      textsSearchResults.appendChild(card);
    });
    setTextsSearchStatus(catalogMatches.length
      ? `${catalogMatches.length} rezultate în catalog.`
      : 'Nu am găsit un autor sau o operă. Pentru căutare în conținut, introdu cel puțin 4 cuvinte.');
    return;
  }
  if (requestId !== textSearchRequestId
    || window.location.hash !== '#texte'
    || textsSearchInput.value !== requestedQuery) {
    return;
  }
  let matchCount = 0;
  const matches = [];
  const maxPhraseMatches = 30;
  const candidates = textCatalog.filter(entry => {
    const workFilter = textsWorkFilter?.value.trim() || '';
    if (selectedAuthor && !(entry.languageGroup === selectedAuthor.languageGroup
      && normalizeTextSearch(entry.author) === normalizeTextSearch(selectedAuthor.author))) return false;
    return !workFilter || normalizeTextSearch(entry.title) === normalizeTextSearch(workFilter);
  });
  if (referenceSearch && !selectedAuthor && !textsWorkFilter?.value.trim()) {
    setTextsSearchStatus('Pentru un reper precis, selectează autorul sau opera; astfel căutarea pornește din colecția corectă.');
    textsBrowser.hidden = false;
    textsSearchResults.hidden = true;
    return;
  }
  let processed = 0;
  setTextsSearchStatus(`Se caută în ${candidates.length.toLocaleString('ro-RO')} documente…`);
  for (let index = 0; index < candidates.length; index += 8) {
    if (requestId !== textSearchRequestId
      || window.location.hash !== '#texte'
      || textsSearchInput.value !== requestedQuery) return;
    const records = await loadTextDocuments(candidates.slice(index, index + 8));
    processed += records.length;
    records.forEach(entry => {
      if (matchCount >= maxPhraseMatches) return;
      const phraseMatches = findTextPhraseParagraphMatches(entry, requestedQuery)
        .slice(0, maxPhraseMatches - matchCount);
      if (phraseMatches.length) {
        matchCount += phraseMatches.length;
        const match = { entry, phraseMatches };
        matches.push(match);
        textsSearchResults.appendChild(createTextResultCard(entry, requestedQuery, phraseMatches));
      }
    });
    if (processed % 80 === 0 || processed === candidates.length) {
      setTextsSearchStatus(`Căutate ${processed.toLocaleString('ro-RO')} din ${candidates.length.toLocaleString('ro-RO')} documente…`);
    }
    if (matchCount >= maxPhraseMatches) break;
  }

  if (!matches.length) {
    setTextsSearchStatus(isPhraseSearch
      ? 'Nu am găsit această frază în paragrafele textelor.'
      : 'Nu am găsit texte care să corespundă căutării.');
    return;
  }

  setTextsSearchStatus(isPhraseSearch
    ? `${matchCount >= maxPhraseMatches ? 'Primele ' : ''}${matchCount} ${matchCount === 1 ? 'potrivire găsită' : 'potriviri găsite'} în paragrafe.`
    : `${matches.length} ${matches.length === 1 ? 'rezultat găsit' : 'rezultate găsite'}.`);
}

function getTextCatalogEntry(reference) {
  const pathParts = reference.path.split('/');
  const languageGroup = getTextLanguageGroup(reference.path);
  const folderAuthor = pathParts[1] || '';
  const profile = getTextAuthorProfile(reference);
  const author = profile?.name || reference.author || folderAuthor;
  const title = typeof reference.title === 'string' ? reference.title.trim() : '';
  return {
    ...reference,
    title,
    author,
    language: getTextLanguage(reference.language, languageGroup),
    languageGroup,
    volume: reference.volume === undefined ? '1' : String(reference.volume),
    chapters: [],
    text: ''
  };
}

function getTextSourceUrl(reference) {
  const fileName = reference.path.split('/').pop();
  const identifiers = fileName.split('.');
  const parts = reference.path.split('/');
  if (reference.languageGroup === 'lat' && identifiers[0]?.startsWith('phi')) {
    if (parts[0] === 'texte_latina' && parts[1] === '2_csel_latina_xml') {
      return `https://github.com/OpenGreekAndLatin/csel-dev/blob/master/data/${parts.slice(2).map(encodeURIComponent).join('/')}`;
    }
    return `https://github.com/PerseusDL/canonical-latinLit/blob/master/data/${identifiers[0]}/${identifiers[1]}/${fileName}`;
  }
  if (reference.languageGroup === 'gr' && identifiers[0]?.startsWith('tlg')) {
    if (parts[0] === 'texte_greaca' && parts[1] === '1_first1kgreek_xml') {
      return `https://github.com/OpenGreekAndLatin/First1KGreek/blob/master/data/${parts.slice(2).map(encodeURIComponent).join('/')}`;
    }
    return `https://github.com/PerseusDL/canonical-greekLit/blob/master/data/${identifiers[0]}/${identifiers[1]}/${fileName}`;
  }
  if (parts[0] === 'texte_greaca' && parts[1] === '1_first1kgreek_xml') {
    return `https://github.com/OpenGreekAndLatin/First1KGreek/blob/master/data/${parts.slice(2).map(encodeURIComponent).join('/')}`;
  }
  if (parts[0] === 'texte_latina' && parts[1] === '2_csel_latina_xml') {
    return `https://github.com/OpenGreekAndLatin/csel-dev/blob/master/data/${parts.slice(2).map(encodeURIComponent).join('/')}`;
  }
  if (parts[0] === 'texte_greaca' && parts[1] === '3_tesserae_greaca') {
    return `https://github.com/cltk/grc_text_tesserae/blob/master/texts/${parts.slice(2).join('/').replace(/\.json$/i, '.tess')}`;
  }
  if (parts[0] === 'texte_latina' && parts[1] === '4_tesserae_latina') {
    return `https://github.com/cltk/lat_text_tesserae/blob/master/texts/${parts.slice(2).join('/').replace(/\.json$/i, '.tess')}`;
  }
  if (parts[0] === 'texte_latina' && parts[1] === '5_latin_library_txt') {
    return `https://github.com/cltk/lat_text_latin_library/blob/master/${parts.slice(2).join('/').replace(/\.json$/i, '.txt')}`;
  }
  return 'https://www.perseus.tufts.edu/';
}

function renderAboutTextSources() {
  const details = document.getElementById('aboutTextSources');
  if (!details || !textCatalog.length) return;

  const status = details.querySelector('.about-sources-status');
  const sourceDefinitions = [
    { id: 'perseus', test: path => /^perseus_/.test(path), name: 'Perseus Digital Library', url: 'https://www.perseus.tufts.edu/' },
    { id: 'first1k', test: path => path.startsWith('texte_greaca/1_first1kgreek_xml/'), name: 'First1KGreek / Open Greek and Latin', url: 'https://github.com/OpenGreekAndLatin/First1KGreek' },
    { id: 'csel', test: path => path.startsWith('texte_latina/2_csel_latina_xml/'), name: 'CSEL / Open Greek and Latin', url: 'https://github.com/OpenGreekAndLatin/csel-dev' },
    { id: 'tess-gr', test: path => path.startsWith('texte_greaca/3_tesserae_greaca/'), name: 'Tesserae / CLTK — greacă', url: 'https://github.com/cltk/grc_text_tesserae' },
    { id: 'tess-lat', test: path => path.startsWith('texte_latina/4_tesserae_latina/'), name: 'Tesserae / CLTK — latină', url: 'https://github.com/cltk/lat_text_tesserae' },
    { id: 'latin-library', test: path => path.startsWith('texte_latina/5_latin_library_txt/'), name: 'The Latin Library / CLTK', url: 'https://github.com/cltk/lat_text_latin_library' }
  ];
  const list = document.createElement('ul');
  list.className = 'about-sources-list';
  sourceDefinitions.forEach(source => {
    const count = textCatalog.filter(reference => source.test(reference.path)).length;
    if (!count) return;
    const item = document.createElement('li');
    const link = document.createElement('a');
    link.href = source.url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.textContent = source.name;
    item.append(link, document.createTextNode(` — ${count.toLocaleString('ro-RO')} documente`));
    list.appendChild(item);
  });
  const manifestItem = document.createElement('li');
  const manifestLink = document.createElement('a');
  manifestLink.href = 'data/texte/texte.json';
  manifestLink.target = '_blank';
  manifestLink.rel = 'noopener noreferrer';
  manifestLink.textContent = 'Manifestul complet al corpusului';
  manifestItem.append(manifestLink, document.createTextNode(` — ${textCatalog.length.toLocaleString('ro-RO')} documente`));
  list.appendChild(manifestItem);
  status?.remove();
  details.querySelector('.about-sources-list')?.remove();
  details.appendChild(list);
}

async function loadTextCatalog() {
  if (textCatalogLoadPromise) return textCatalogLoadPromise;
  if (textCatalogLoaded) return true;

  textCatalogLoadPromise = (async () => {
    try {
      const discoveryPromise = fetch('/api/texts').catch(error => {
        console.info('Descoperirea dinamică a textelor nu este disponibilă; se folosește manifestul local.', error);
        return null;
      });
      const manifestPromise = fetch('data/texte/texte.json').then(
        response => ({ response }),
        error => ({ error })
      );
      const [discoveryResponse, manifestResult] = await Promise.all([
        discoveryPromise,
        manifestPromise,
        loadAuthorProfiles(),
        loadAuthorNamesMapping()
      ]);
      let references = [];
      if (discoveryResponse?.ok) {
        try {
          references = validateTextDatabase(await discoveryResponse.json());
        } catch (error) {
          console.info('Descoperirea dinamică a textelor nu este disponibilă; se folosește manifestul local.', error);
        }
      }

      if (!references.length || references.some(reference =>
        !reference.title || !reference.language || reference.volume === undefined
      )) {
        if (manifestResult.error) throw manifestResult.error;
        const manifestResponse = manifestResult.response;
        if (!manifestResponse.ok) throw new Error(`Răspuns HTTP ${manifestResponse.status}`);
        const manifestReferences = validateTextDatabase(await manifestResponse.json());
        if (!references.length) {
          references = manifestReferences;
        } else {
          const metadataByPath = new Map(manifestReferences.map(reference => [reference.path, reference]));
          references = references.map(reference => {
            const metadata = metadataByPath.get(reference.path) || {};
            return {
              ...metadata,
              ...reference,
              title: reference.title || metadata.title,
              author: reference.author || metadata.author,
              language: reference.language || metadata.language,
              volume: reference.volume ?? metadata.volume
            };
          });
        }
      }

      textCatalog = references.map(getTextCatalogEntry);
      if (!textCatalog.length) throw new Error('Manifestul de texte nu conține documente.');
      unifyTextCatalogAuthors();
      buildTextCatalogSearchIndex();
      textCatalogLoaded = true;
      populateTextSearchFilters();
      renderAboutTextSources();
      if (window.location.hash === '#texte'
        && !textsSearchInput.value.trim()
        && !showingTextFavoritesPage) {
        renderTextBrowser();
      }
      return true;
    } catch (error) {
      textCatalogLoaded = false;
      console.error('Nu s-a putut încărca catalogul de texte.', error);
      setTextsSearchStatus('Nu s-a putut încărca lista de texte. Verifică manifestul și reîncearcă.', 'error');
      return false;
    } finally {
      textCatalogLoadPromise = null;
    }
  })();
  return textCatalogLoadPromise;
}

function loadAndCacheTextDocument(reference) {
  if (textDocumentCache.has(reference.path)) {
    return Promise.resolve(textDocumentCache.get(reference.path));
  }
  if (textDocumentLoadPromises.has(reference.path)) {
    return textDocumentLoadPromises.get(reference.path);
  }

  const promise = loadTextDocument(reference).then(document => {
    textDocumentCache.set(reference.path, document);
    if (!textDatabase.some(entry => entry.path === document.path)) textDatabase.push(document);
    return document;
  }).finally(() => textDocumentLoadPromises.delete(reference.path));
  textDocumentLoadPromises.set(reference.path, promise);
  return promise;
}

function prefetchTextWork(languageGroup, author, title) {
  const references = textCatalog.filter(entry =>
    entry.languageGroup === languageGroup
    && entry.author === author
    && entry.title === title
  );
  references.forEach(reference => {
    void loadAndCacheTextDocument(reference).catch(error => {
      console.warn(`Nu s-a putut preîncărca opera „${title}”.`, error);
    });
  });
}

async function loadTextDocuments(references) {
  const pending = references
    .filter(reference => !textDocumentCache.has(reference.path))
    .filter((reference, index, list) =>
      list.findIndex(item => item.path === reference.path) === index);

  const results = await Promise.allSettled(pending.map(loadAndCacheTextDocument));
  const failures = results
    .filter(result => result.status === 'rejected')
    .map(result => result.reason);
  if (failures.length) {
    console.error('Unele documente nu au putut fi încărcate.', failures);
    setTextsSearchStatus(
      `Nu s-au putut încărca ${failures.length} ${failures.length === 1 ? 'document' : 'documente'} text. Reîncearcă mai târziu.`,
      'error'
    );
  } else {
    setTextsSearchStatus('');
  }

  return references
    .map(reference => textDocumentCache.get(reference.path))
    .filter(Boolean);
}

async function chooseRandomTextExcerpt(languageGroup) {
  if (!textCatalogLoaded && !await loadTextCatalog()) {
    throw new Error('Catalogul textelor nu este disponibil.');
  }
  const references = textCatalog.filter(entry => entry.languageGroup === languageGroup);
  if (!references.length) throw new Error('Nu există texte pentru această limbă.');

  let lastError = null;
  const remainingReferences = [...references];
  let attempts = 0;
  let closestCandidate = null;
  const otherLanguage = languageGroup === 'gr' ? 'lat' : 'gr';
  const targetLength = previousTextExcerptLengths[otherLanguage] || 260;
  while (remainingReferences.length && attempts < 10) {
    attempts += 1;
    const reference = randomItem(remainingReferences);
    remainingReferences.splice(remainingReferences.indexOf(reference), 1);
    let document;
    try {
      document = await loadAndCacheTextDocument(reference);
    } catch (error) {
      lastError = error;
      console.warn(`Nu s-a putut încărca fragmentul din ${reference.path}.`, error);
      continue;
    }

    const candidates = document.chapters.flatMap(chapter => {
      const paragraphs = chapter.paragraphs
        .map(paragraph => normalizeDailyExcerpt(paragraph))
        .filter(Boolean);
      return paragraphs.map((paragraph, paragraphIndex) => ({
        paragraph,
        chapter,
        record: document,
        text: buildDailyExcerpt(paragraphs, paragraphIndex)
      })).filter(candidate => candidate.text
        && `${document.path}:${chapter.number}:${candidate.text}` !== previousTextSelections[languageGroup]);
    });
    if (!candidates.length) continue;

    const scored = candidates
      .map(candidate => {
        const renderedText = completeTextExcerpt(candidate.text, 300, 380);
        return {
          ...candidate,
          renderedText,
          score: Math.abs(Array.from(renderedText).length - targetLength)
            + (/[.!?;··]["”»')]*$/.test(renderedText) ? 0 : 80)
        };
      })
      .sort((left, right) => left.score - right.score);
    const bestCandidate = scored[0];
    if (!closestCandidate || bestCandidate.score < closestCandidate.score) {
      closestCandidate = bestCandidate;
    }
    if (bestCandidate.score > 65 && attempts < 10) continue;

    const selected = bestCandidate;
    previousTextSelections[languageGroup] =
      `${document.path}:${selected.chapter.number}:${selected.text}`;
    previousTextExcerptLengths[languageGroup] = Array.from(selected.renderedText).length;
    return {
      text: selected.renderedText,
      author: document.author,
      title: document.title,
      chapter: selected.chapter,
      record: document
    };
  }

  if (closestCandidate) {
    previousTextSelections[languageGroup] =
      `${closestCandidate.record.path}:${closestCandidate.chapter.number}:${closestCandidate.text}`;
    previousTextExcerptLengths[languageGroup] = Array.from(closestCandidate.renderedText).length;
    return {
      text: closestCandidate.renderedText,
      author: closestCandidate.record.author,
      title: closestCandidate.record.title,
      chapter: closestCandidate.chapter,
      record: closestCandidate.record
    };
  }

  if (lastError) {
    throw new Error(`Nu s-a putut încărca niciun text: ${lastError.message}`, { cause: lastError });
  }
  throw new Error('Nu există paragrafe disponibile în textele acestei limbi.');
}

function createTextHighlightCard(languageGroup, selection) {
  const card = document.createElement('article');
  card.className = 'daily-selection-card daily-text-card';
  card.dataset.dailyLanguage = languageGroup;
  const heading = document.createElement('h3');
  heading.textContent = languageGroup === 'gr' ? 'Greacă veche' : 'Latină';
  const quote = document.createElement('blockquote');
  quote.className = 'daily-selection-quote';
  const quoteLink = document.createElement('button');
  quoteLink.type = 'button';
  quoteLink.className = 'daily-text-link';
  quoteLink.textContent = selection.text;
  quoteLink.setAttribute('aria-label', `Deschide textul „${selection.title}”, ${selection.chapter.heading || `capitolul ${selection.chapter.number}`}`);
  quoteLink.addEventListener('click', () => openHighlightedText(selection));
  quote.appendChild(quoteLink);
  
  // Adauga TTS pentru fragment dacă browserul le suportă
  if (typeof tts !== 'undefined' && tts.isSupported()) {
    const ttsContainer = document.createElement('div');
    addTTSControls(ttsContainer, selection.text, languageGroup);
    quote.appendChild(ttsContainer);
  }

  const attribution = document.createElement('p');
  attribution.className = 'daily-selection-attribution';
  const chapterLabel = selection.chapter.heading
    ? ` — ${selection.chapter.heading}`
    : ` — capitolul ${selection.chapter.number}`;
  const displayAuthor = getDisplayName(selection.author, languageGroup === 'gr' ? 'grc' : 'lat');
  const attributionText = [displayAuthor, selection.title].filter(Boolean).join(' · ');
  if (attributionText) {
    const attributionLink = document.createElement('button');
    attributionLink.type = 'button';
    attributionLink.className = 'daily-attribution-link';
    attributionLink.textContent = attributionText;
    attributionLink.setAttribute('aria-label', `Deschide textul de bază „${selection.title}”`);
    attributionLink.addEventListener('click', () => openHighlightedText(selection));
    attribution.append(attributionLink);
  }
  attribution.append(document.createTextNode(chapterLabel));
  const footer = document.createElement('div');
  footer.className = 'daily-text-footer';
  footer.append(attribution, createDailyCardRefreshButton(
    `Reîmprospătează fragmentul din ${languageGroup === 'gr' ? 'greacă veche' : 'latină'}`,
    () => refreshTextHighlight(languageGroup)
  ));
  card.append(heading, quote, footer);
  return card;
}

function openHighlightedText(selection) {
  const record = selection.record;
  if (!record?.chapters?.length) return;

  showingTextFavoritesPage = false;
  navigateToSitePage('texts');
  textNavigation = {
    level: 'chapters',
    languageGroup: record.languageGroup,
    author: record.author,
    work: record.title,
    volume: String(record.volume)
  };
  activeTextChapter = null;
  pushTextBrowserHistoryState();
  textNavigation.level = 'chapter';
  activeTextChapter = { record, chapter: selection.chapter };
  pushTextBrowserHistoryState();
  renderTextBrowser();
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

async function refreshTextHighlight(languageGroup) {
  const currentCard = textsDailyCards.querySelector(`[data-daily-language="${languageGroup}"]`);
  try {
    if (!textCatalogLoaded && !await loadTextCatalog()) {
      throw new Error('Catalogul textelor nu este disponibil.');
    }
    const selection = await chooseRandomTextExcerpt(languageGroup);
    const nextCard = createTextHighlightCard(languageGroup, selection);
    if (currentCard?.isConnected) currentCard.replaceWith(nextCard);
    else textsDailyCards.appendChild(nextCard);
  } catch (error) {
    console.error(`Nu s-a putut reîmprospăta fragmentul pentru ${languageGroup}.`, error);
    const title = languageGroup === 'gr' ? 'Greacă veche' : 'Latină';
    const nextCard = createDailyMessageCard(
      title,
      'Nu s-a putut încărca un fragment. Reîncearcă.',
      true,
      () => refreshTextHighlight(languageGroup),
      languageGroup
    );
    if (currentCard?.isConnected) currentCard.replaceWith(nextCard);
    else textsDailyCards.appendChild(nextCard);
  }
}

async function refreshTextHighlights(force = false) {
  if (textsDailyLoadPromise) return textsDailyLoadPromise;
  if (textsDailyLoaded && !force) return;

  textsDailySection.hidden = textNavigation.level !== 'collections' || showingTextFavoritesPage;
  textsDailyCards.replaceChildren(
    createDailyMessageCard('Greacă veche', 'Se caută un fragment…', false, () => refreshTextHighlight('gr'), 'gr'),
    createDailyMessageCard('Latină', 'Se caută un fragment…', false, () => refreshTextHighlight('lat'), 'lat')
  );
  const request = (async () => {
    const results = await Promise.all(['gr', 'lat'].map(async languageGroup => {
      try {
        return { languageGroup, selection: await chooseRandomTextExcerpt(languageGroup) };
      } catch (error) {
        console.error(`Nu s-a putut alege fragmentul pentru ${languageGroup}.`, error);
        return { languageGroup, error };
      }
    }));

    textsDailyCards.replaceChildren(...results.map(result =>
      result.selection
        ? createTextHighlightCard(result.languageGroup, result.selection)
        : createDailyMessageCard(
          result.languageGroup === 'gr' ? 'Greacă veche' : 'Latină',
          'Nu s-a putut încărca un fragment. Reîncearcă.',
          true,
          () => refreshTextHighlight(result.languageGroup),
          result.languageGroup
        )
    ));
    textsDailyLoaded = results.every(result => Boolean(result.selection));
  })();
  textsDailyLoadPromise = request;
  try {
    await request;
  } finally {
    if (textsDailyLoadPromise === request) textsDailyLoadPromise = null;
  }
}

async function loadTextDatabase() {
  if (textDatabaseLoadPromise) return textDatabaseLoadPromise;
  if (textDatabaseLoaded) return true;

  textDatabaseLoaded = true;
  setTextsSearchStatus('Se încarcă textele…');
  textDatabaseLoadPromise = (async () => {
    try {
      if (!textCatalogLoaded && !await loadTextCatalog()) {
        throw new Error('Catalogul textelor nu este disponibil.');
      }
      const loadedDocuments = await Promise.allSettled(
        textCatalog.map(reference => loadAndCacheTextDocument(reference))
      );
      const failedDocuments = loadedDocuments
        .filter(result => result.status === 'rejected')
        .map(result => result.reason);
      if (failedDocuments.length) {
        console.error('Unele documente nu au putut fi încărcate.', failedDocuments);
      }
      if (!textDatabase.length) {
        throw new Error(failedDocuments[0]?.message || 'Nu s-a putut încărca niciun document.');
      }
      if (showingTextFavoritesPage) {
        renderTextFavoritesPage();
        setTextsSearchStatus('');
      }
      return true;
    } catch (error) {
      textDatabaseLoaded = false;
      console.error('Nu s-a putut încărca baza de texte.', error);
      setTextsSearchStatus('Nu s-au putut încărca documentele. Verifică data/texte/texte.json și reîncearcă.', 'error');
      return false;
    }
  })();
  const loadPromise = textDatabaseLoadPromise;
  const loaded = await loadPromise;
  if (textDatabaseLoadPromise === loadPromise) textDatabaseLoadPromise = null;
  return loaded;
}

