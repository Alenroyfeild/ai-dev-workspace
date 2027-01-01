"""What the user marked private in a chat must not come back through the words of the assistant.

The marked message itself is never saved. But the assistant read it and may say it again, and its last word is saved as the next step.
Words are compared here, not meanings: a name, a number, or enough other words of one marked sentence. The same thing in quite other
words is not found. Nothing of this is stored: it is read from the chat each time."""
import re
import unicodedata

# Too common to tell anything: with these alone no sentence is known again. The second half are the words of every work plan.
_bare = lambda text: unicodedata.normalize('NFC', re.sub('[\u0300-\u036f]', '', unicodedata.normalize('NFKD', text)))  # é is e
_EVERYDAY = frozenset(re.findall(r'\w+', _bare('''the and for are was were you your not but can could has have had his her him its our out who why how all any one two new now nor say said says see set get got let
    put too yes via per off own than that then them they this these those there their with will would what when where which while from into over under about after again against also always another anybody
    because been before being below between both does doing done down each else even ever every everybody everything first here just keep kept last less like make made makes many more most much must need
    needs never next nobody none nothing only other others please same shall should since some something somebody soon still such take takes tell until very want wants well without yet thank thanks okay
    use used uses using run runs may might don didn doesn isn aren won cannot secret private
    add added build built call change changed check checked clean close code commit continue copy create created delete deploy edit explain file files find finish fix fixed folder follow forget give goes going
    help implement install line lines list look merge move moved open part plan prepare print project read ready remove rename replace report review rewrite save saved send show start started status step steps
    stop task tasks test tested tests text thing things today try turn update updated word words work working write wrote
    api apis cli css csv html http https json pdf readme sql todo url urls xml yaml
    bash django flask git java javascript kotlin linux macos node npm php python react ruby rust swift typescript windows
    sure later perfect good great nice cool fine right exactly correct maybe yeah yep nope hello super genau gut prima vale perfecto claro theek accha
    der die das den dem des ein eine einen einem einer und oder aber nicht ist sind war wird werden auch noch nur für mit von vom bei beim nach aus auf zum zur über unter vor bis als wie wenn dass weil
    wir sie ich mir uns ihr ihre mein meine dein deine sein seine haben hat kann muss soll alle alles diese dieser dieses bitte schon sehr hier dann danke
    los las una uno del por para con sin que como más muy pero cuando donde este esta esto son está están hay ser todo todos nos sus favor gracias
    les une dans pour avec sur par est sont pas plus qui mais merci hai aur karo kar nahi haan''')))
# The words of every piece of software and every office. One of them says nothing, and two of them neither ("customer number"),
# but where a marked sentence has no other words they count like others.
_WORK = frozenset(re.findall(r'\w+', _bare('''account accounts admin alert app application backend backup beta board body booking bookings branch browser bug bugs button buttons cache calendar card cart chart charts client clients
    cloud cluster column columns comment comments companies company config contact contacts container content credit customer customers dark dashboard data database date dates day days demo design device docs document email empty endpoint
    entry entries environment error errors event events example export exports fail failed fails feature features field fields filter flag flags font footer form format forms free full function group handler header home host
    hour hours icon image images import imports index info input interface invoice invoices item items job jobs key keys label language layout level library light limit link links list lists load local log login logs logo mail
    mails main member members memory menu message messages method migration missing mobile mode model module modules month months name names node note notes notification number numbers online option order orders output
    package page pages parser password passwords path payment payments permission permissions phone plan plans plugin pod pods port product products profile query queue record records region release releases request requests
    response result results role roles root route row rows schema screen screens script search section server servers service session sessions setting settings setup shop site size slow source staging state store string style summary supplier suppliers
    support sync system tab table tables tag team template tester testers theme ticket time timeout title token tokens tool tools total type types upgrade upload user users value values variable version versions view views warning
    web webhook website week weeks widget window worker workers wrong year years
    adresse adressen anwendung anzahl arbeit artikel aufgabe aufgaben bericht berichte bestellung bestellungen bild bilder buchhaltung buchung buchungen datei dateien daten datenbank datum druck eingabe eintrag einträge ende
    fehler feld felder firma formular funktion internet kunde kunden lager lieferant lieferanten lieferadresse lieferadressen liste listen meldung meldungen menü mitarbeiter monat monate monaten name nummer oberfläche ordner passwort preis preise preisen
    produkt produkte projekt rechnung rechnungen rechte rolle rollen schnittstelle seite seiten spalte spalten suche tabelle tabellen tag tage termin termine woche wochen zahl zahlen zeile zeilen zeit zugang
    archivo archivos botón calendario campo campos cliente clientes columna contraseña correo correos datos día días empresa equipo errores factura facturas fecha fechas fila filas formulario función lista listas mensaje mensajes
    mes meses nombre número página páginas pantalla persona personas precio precios producto productos proyecto prueba pruebas rol servidor sistema soporte tabla tablas tiempo usuario usuarios versión''')))
# One of these alone gives a secret away.
_ALONE = frozenset(re.findall(r'\w+', '''salary interview pregnant pregnancy cancer depression therapy hospital illness disease diagnosis surgery divorce divorced lawsuit lawyer fired layoff layoffs resign resigned
    resignation bankrupt bankruptcy broke debt debts acquisition merger takeover investor funding promotion medication antidepressants therapist anxiety burnout rehab affair custody severance'''))
_ME = frozenset(('i', 'my', 'me', 'he', 'she', 'his', 'her'))  # who says so much about a person: the one word that tells something is enough
_AFTER_A_VERB = frozenset(re.findall(r'\w+', 'a about all an as at by for from her him his in into it its me my of off on our out that the them these this those to up us with your'))
_DOES = frozenset(re.findall(r'\w+', 'agreed asked asks bought buys called calls cancelled cancels gets got hates hired joined joins leaves left owes paid pays quit refused said says sells signed signs sold sued sues wanted wants'))  # what people and firms do
_BEFORE_A_NAME = re.compile(r'\b(?:in|at|with|from|by|for|met|(?:talk|speak|write|send|sell|go|move|belong)(?:s|ing)? to|(?:spoke|wrote|sent|sold|went) to)\s+$', re.I)  # "in porto", not "in the page"
_AS_DIGIT = {name: str(number) for number, name in enumerate(re.findall(r'\w+', 'two three four five six seven eight nine'), 2)}
_MONTHS = tuple(re.findall(r'\w+', 'january february march april may june july august september october november december'))
_AS_MONTH = {**{name[:3]: name for name in _MONTHS}, 'sept': 'september'}
_DATE = re.compile(r'(?<![\d.])(?:(?P<y>\d{4})-(?P<m>\d\d)-(?P<d>\d\d)(?!\d)|(?P<d2>\d\d?)\.(?P<m2>\d\d?)\.(?:(?P<y2>\d{4}|\d\d)\b|(?!\d)))')
_IN_NUMBERS = re.compile(r"(?<=\d)[.,:'\u2019](?=\d)|(?<=\w)&(?=\w)")
_SEAMS = re.compile(r'(?<=\d)(?=[^\W\d_])|(?<=[a-z\u00df-\u00f6\u00f8-\u00ff])(?=[A-Z])')  # "45k" is "45 k", "GreenLeaf" is "Green Leaf"
_SIGNS = {'%': ' percent ', '€': ' euro ', '$': ' dollar ', '£': ' pound ', '¥': ' yen ', '₹': ' rupee '}
_MARKS = re.compile('[\u200b\u200c\u200d\u2060\ufeff\u00ad]')  # no width: they only part a word for a program
# A word is what stands between blanks and signs. `\w+` would cut Hindi and others at each vowel sign.
_WORD = re.compile(r'[^\s\x00-/:-@\[-`{-\xbf\u060c\u061b\u061f\u0964\u0965\u2000-\u206f\u2190-\u2bff\u3000-\u303f\u30fb]+')
_NO_BLANKS = re.compile(r'[\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]')  # Thai, Japanese, Chinese ...: no blanks between words
_SENTENCE = re.compile(r'((?<=[.!?。！？।])\s+|(?<=[。！？])|\n+)')
_END = re.compile(r'(?<!\W)\W*\Z')
_PART = re.compile(r'([;,；，、：]\s*|:\s+|(?<!\s)\s+[–—-]\s+|(?<!\s)\s+(?:and|but|so|then|before|after|until|till|once|when|because|with|for|on|by|to)\s+)', re.I)
_STEP = re.compile(r'\W*next (?:step|action)\W+(?:(?:is|will be)\b\W*)?', re.I)
_VALUE = re.compile(r'\b(?:is|are|was|am|will be)\s+|[:=]\s*|\b(?:i|he|she)\s+ha(?:ve|s)\s+(?:an?\s+)?(?=\S+(?:\s+\S+)?\s*$)', re.I)  # "the code word is bluebird": what follows is the secret itself
# A password or a name that somebody gives to something may be a word of every plan, and people write it without "is".
_GIVEN = r'(?:pass(?:word|wort|phrase|code)|pwd?|pin|(?:code|user|branch|project|new|secret|nick) ?(?:name|word))'
_NAMED = re.compile(rf"""\b(?P<sure>(?:{_GIVEN}|name)(?:\s+(?:is|was|will\s+be|should\s+be)\b|\s*[:=])|\b(?:is|are|was|be|its|it['’]s)\s+(?:called|named)|call\s+it)\s*(?:now\s+)?(?=\S+(?:\s+\S+)?(?:\s\W*)?$)
                         |(?:\b(?:{_GIVEN}|called|named)|^\W*(?:pass|project|key|token|login(?:\s+\w+)?))\s+(?=\S+(?:\s\W*)?$)""", re.I | re.X)
_AS_NAME = re.compile(rf"(?<!\S)(?=\S+\s+as\s+(?:(?:the|an?|our|my|new)\s+)*(?:{_GIVEN}|name)\b)", re.I)  # "use bluebird as password"
_NO_NAME = frozenset(re.findall(r'\w+', '''again anywhere away back bad broken budget correct deadline dependencies empty everywhere free friday generator gone hidden internal later legacy long longer lost lunch manager meeting missing monday nowhere
    old once policies policy prompt public reset rules same short shorter sick slow somewhere stolen stronger strength tomorrow trouble twice usage versions visible weak wrong yesterday'''))  # "the name is missing", "a password reset"
_NOT_TYPED = re.compile(r'\s*(?:<(?:task-notification|agent-message)[\s>]|Another Claude session sent a message|This session is being continued from a previous conversation)')
_WRAPPER = re.compile(r'<(system-reminder|ide_\w+|command-(?:name|message|args)|bash-(?:input|stdout|stderr)|local-command-\w+)>')
LEFT_OUT = '(private)'
_after_step = lambda text: text[at.end():] if (at := _STEP.match(text)) else text
_LONG = 60  # a marked text with more words than this shares common words with every answer: there only names, larger numbers and most of a sentence count


def typed(text):
    """What a person typed of a message of the user: Claude Code writes reports of helpers, output of commands and hints of its own as such messages too."""
    if _NOT_TYPED.match(text): return ''
    kept, at, open_ones = [], 0, set()
    for tag in _WRAPPER.finditer(text):
        name = tag[1]
        if tag.start() < at or name in open_ones: continue
        end = text.find(f'</{name}>', tag.end())
        if end < 0: open_ones.add(name); continue
        inside = text[tag.end():end]; kept.append(text[at:tag.start()]); at = end + len(name) + 3
        if name in ('command-args', 'bash-input') or name == 'command-name' and inside.strip().lower() == '/private': kept.append(inside + ' ')  # `/plan …`, `! …`, `/private …`
    return ''.join([*kept, text[at:]]).lstrip() if at else text


def _date(at):
    """14.3.2027 and 2027-03-14 as "14 march 2027"; "4.11." may also be a price at the end of a sentence, so it stays a number too."""
    day, month = int(at['d'] or at['d2']), int(at['m'] or at['m2'])
    return f'{day} {_MONTHS[month - 1]} {at["y"] or at["y2"] or at["d2"] + at["m2"]} ' if 0 < day < 32 and 0 < month < 13 else at[0]


def _plain(text):
    """One spelling for the same letters, numbers and dates: 45,000 is 45000, 7 € is 7 euro, é is e."""
    if not text.isascii(): text = _bare(_MARKS.sub('', text))
    text = _DATE.sub(_date, text)
    return _SEAMS.sub(' ', re.sub('[%€$£¥₹]', lambda sign: _SIGNS[sign[0]], _IN_NUMBERS.sub('', text)))


def _is_given(given, at, key):
    """Whether this word is the password or the name that the sentence gives."""
    there = at >= given.end() if given.re is _NAMED else at == given.end()
    if not there or key in _EVERYDAY or key in _NO_NAME: return False
    return bool(given.groupdict().get('sure')) or key not in _WORK and not (len(key) > 4 and key.endswith(('ly', 'ed', 'ing')))  # "the password expired"


def _words(text, values=False):
    """The words of one sentence in their order: (word, 2 for a name or a larger number, 1 for one that may be a name, else 0).
    With `values`, what stands at the end after "is" or a colon counts as a name, and so does a password or a name that is given there."""
    text = _plain(text); found, value = [], None
    for at in _VALUE.finditer(text) if values else (): value = at.end()
    if value is not None and not 0 < len(_WORD.findall(text[value:])) <= 4: value = None
    given = next((at for pattern in (_NAMED, _AS_NAME) for at in pattern.finditer(text)), None) if values else None
    for match in _WORD.finditer(text):
        word = match.group(); key = word.casefold(); key = _AS_DIGIT.get(key) or _AS_MONTH.get(key, key); before = match.start() - 1
        while before >= 0 and text[before] in ' \t*_`#': before -= 1
        before = text[before:before + 1] if before >= 0 else ''
        if _NO_BLANKS.search(word):
            found += [(word[n:n + 4], 2) for n in range(max(1, len(word) - 3))] if len(word) > 2 else [(word, 0)]
            continue
        if any(map(str.isdigit, key)): name = 2 if len(key) > 1 and not re.fullmatch(r'v\d+', key) else 0
        elif key in _ALONE or given and _is_given(given, match.start(), key): name = 2
        elif key in ('may', 'will', 'page', 'day', 'field', 'key', 'light', 'home'): name = 2 if word[0].isupper() and word[1:].islower() and (before.isalnum() or value is not None and match.start() >= value) else 0
        elif key in _EVERYDAY or key in _WORK: name = 0
        elif value is not None and match.start() >= value: name = 2
        elif word[0].isupper(): name = 2 if before.isalnum() or before == ',' else 1
        else: name = 2 if values and not key.endswith(('s', 'ing')) and _BEFORE_A_NAME.search(text, max(0, match.start() - 20), match.start()) else 0
        found.append((key, name))
    return found


def _same(one, other):
    """The same word, also with another ending: "invoice" and "invoices", a Russian name in another case."""
    if one == other: return True
    if len(one) > len(other): one, other = other, one
    if len(one) < 4 or not one[-1].isalpha() or not other[-1].isalpha(): return False
    stem = one[:-1] if len(one) > 5 else one
    return other.startswith(stem) and len(other) - len(stem) <= (4 if len(one) > 5 else 2)


def _telling(words, also=()):
    """The words that say something, the common ones left out."""
    return [(key, name) for key, name in words if name == 2 or len(key) > 2 and key not in _EVERYDAY or key in also]


def _with_digit(words, best=False):
    """Each single digit with its neighbour: "8 percent", "3 may". Alone it says nothing. With `best`, a common word only when there is no other neighbour."""
    keys = [key for key, _ in words]; found = set()
    for n, key in enumerate(keys):
        if len(key) > 1 or not key.isdigit(): continue
        beside = [other for other in (*keys[max(0, n - 1):n], *keys[n + 1:n + 2]) if other not in (key, 'times')]
        if best: beside = [other for other in beside if other not in _EVERYDAY or other == 'may'] or beside
        found |= {frozenset((key, other.rstrip('s') or other)) for other in beside}
    return found


def _joined(words):
    """Names and numbers of at least six signs, written as one word -> their words: "green leaf", "0171 5550199"."""
    runs = [[]]
    for key, name in words:
        if name or key.isdigit(): runs[-1].append(key)
        else: runs.append([])
    runs = [run for run in runs if len(run) > 1] + [[key] for key, name in words if name == 2]
    return {whole: run for run in runs if len(whole := ''.join(run)) > 5 or len(whole) > 3 and whole.isdigit()}


def _threes(words):
    """Three words side by side of which one says something: "a new job"."""
    keys = [key for key, _ in words]; tells = {key for key, _ in _telling(words)}; tells = tells - _WORK or tells
    return {three for three in zip(keys, keys[1:], keys[2:]) if not tells.isdisjoint(three)}


def _fives(words):
    """Five words side by side are a copy, also when all of them are common."""
    keys = [key for key, _ in words]
    return {five for five in zip(keys, keys[1:], keys[2:], keys[3:], keys[4:]) if not _EVERYDAY.issuperset(five)}


class Private:
    """The marked sentences of one chat, and what the user says openly in it."""

    def __init__(self):
        self._sentences, self._with = [], {}  # which sentences have a word with these first four letters; '' for a sentence of common words only
        self._short, self._digits, self._three, self._five, self._names = set(), set(), set(), set(), {}  # short words that name something; digits with their neighbour; three and five words side by side; names and numbers as one word, by their first three signs
        self._open, self._free, self._asked = [], None, {}

    def __bool__(self): return bool(self._sentences)

    def add(self, text):
        """Text that somebody marked, without its mark."""
        text = _plain(text); every = _WORD.findall(text); long = len(every) > _LONG
        sentences = [words for sentence in _SENTENCE.split(text) if (words := _words(sentence, not long))]
        if long:
            small = {word.casefold() for word in every if word[0].islower()}  # "Git" is no name where "git" stands too
            sentences = [[(key, 0 if key in small or key.isdigit() and len(key) < 3 else name) for key, name in words] for words in sentences]
        for words in sentences:
            if not long and len(words) > 1 and len(words[0][0]) > 3 and (words[0][1] == 1 and words[1][0] not in _AFTER_A_VERB or words[1][0] in _DOES and words[0][0] not in _EVERYDAY and words[0][0] not in _WORK):
                words[0] = words[0][0], 2  # "Nightingale signed", not "Publish it"
            there = _telling(words); self._digits |= _with_digit(words, best=True)
            if not long and len(there) == 1 and len(there[0][0]) > 3 and there[0][0] not in _WORK and not _ME.isdisjoint(key for key, _ in words): there = [(there[0][0], 2)]
            if not long: self._three |= _threes(words)
            self._five |= _fives(words)
            self._short |= {key for key, name in there if len(key) < 3 or key in _EVERYDAY}
            for whole, run in _joined(words).items(): self._names.setdefault(whole[:3], {})[whole] = run
            places = {}
            for m, (key, _) in enumerate(there): places.setdefault(key[:4], []).append(m)
            for start in places or ('',): self._with.setdefault(start, []).append(len(self._sentences))
            self._sentences.append((words, there, places, long))

    def said_openly(self, text):
        """What the user says without a mark is free to be saved."""
        if text := typed(text): self._open.append(text); self._free = None; self._asked = {}

    def _is_open(self, *keys):
        """Whether the user says these words openly too, side by side."""
        if keys not in self._asked: self._asked[keys] = any(self._side_by_side(order) for order in {keys, keys[::-1]} if order)
        return self._asked[keys]

    def _side_by_side(self, keys):
        from .core import strip_private
        if self._free is None:
            words, at = [], {}  # each word that the user typed openly, and where words with these first four letters stand
            for text in self._open:
                for line in _plain(strip_private(text) if '<' in text else text).splitlines():
                    for word in _WORD.findall(line):
                        key = word.casefold(); key = _AS_DIGIT.get(key) or _AS_MONTH.get(key, key)
                        for piece in [word[n:n + 4] for n in range(max(1, len(word) - 3))] if _NO_BLANKS.search(word) else [key]: at.setdefault(piece[:4], []).append(len(words)); words.append(piece)
                    words.append('')
            self._free = words, at
        words, at = self._free
        for n in at.get(keys[0][:4], ()):
            left = list(keys)
            for key in words[n:n + 40]:  # common words between them do not count
                if not key or not left: break
                if _same(key, left[0]): del left[0]
                elif len(key) > 2 and key not in _EVERYDAY or key.isdigit() and len(key) > 1: break
            if not left: return True
        return False

    def _in(self, text):
        """Whether this text says one of the marked sentences again, or its core."""
        said = _words(text); telling = _telling(said, self._short); keys = [key for key, _ in said]; spoken = ' '.join(['', *keys, ''])
        if not said: return False
        if any(not self._is_open(*pair) for pair in _with_digit(said) & self._digits): return True
        if any(not self._is_open(*(key for key, _ in _telling([(key, 0) for key in five]))) for five in _fives(said) & self._five): return True
        for three in {*zip(keys, keys[1:], keys[2:])} & self._three:
            if not self._is_open(*(key for key, _ in _telling([(key, 0) for key in three]))): return True
        for n in range(len(keys)):
            as_one = ''.join(keys[n:n + 5])  # with other blanks it is the same name or number
            if any(as_one.startswith(whole) and not self._is_open(*run) and not self._is_open(whole) for whole, run in self._names.get(as_one[:3], {}).items()): return True
        for number in sorted({number for start in ('', *{key[:4] for key, _ in telling}) for number in self._with.get(start, ())}):
            words, there, places, long = self._sentences[number]; whole = ' '.join(['', *(key for key, _ in words), ''])
            if (len(words) > 4 or len(words) > 1 and len(there) > 2 * long) and whole in spoken and not self._is_open(*(key for key, _ in there)): return True
            work = _WORK if any(name == 2 or key not in _WORK for key, name in there) else frozenset()
            both = [(n, m) for n, (key, _) in enumerate(telling) for m in places.get(key[:4], ()) if _same(key, there[m][0])]
            pairs = set(both)
            for n, m in both:
                named = telling[n][1] + there[m][1] > 1 and (there[m][1] or not long)
                if (named or len(words) == 1 and not long and there[m][0] not in _WORK) and not self._is_open(telling[n][0]): return True
                if not long and ((n + 1, m + 1) in pairs or (n + 1, m - 1) in pairs):  # two words side by side: "launch day"
                    pair, names = (telling[n][0], telling[n + 1][0]), telling[n][1] + telling[n + 1][1] > 1
                    if (names or max(map(len, pair)) > 4 and not work.issuperset(pair) and not all(self._is_open(key) for key in pair)) and not self._is_open(*pair): return True
            shared = {there[m][0] for n, m in both if len(there[m][0]) > 3 and not self._is_open(telling[n][0])}
            other = shared - work
            if len(shared) > 2 and len(shared) * (4 if other and not long else 2) >= len(there) or len(shared) == 2 and other and len(there) < 7 and not long: return True
        return False

    def _cut(self, text, end):
        """This sentence, less its last `end` signs, with `(private)` for the parts that say it: one part alone, or a few beside each other that say it together."""
        split = _PART.split(text); parts, between, group = split[::2], [*split[1::2], ''], {}  # group: which parts were left out together
        def said(which): return ''.join(' ' if n in group else parts[n] + between[n] for n in which)
        size, every = 1, range(len(parts))
        while size <= min(len(parts), 9) and (size == 1 or self._in(said(every))):
            for n in range(len(parts) - size + 1):
                which = range(n, n + size)
                if group.keys().isdisjoint(which) and self._in(said(which)): group.update(dict.fromkeys(which, n))
            size += 1
        if self._in(said(every)): return LEFT_OUT  # the words are spread over many parts
        rest = ''.join((LEFT_OUT if n in group else part) + between[n] for n, part in enumerate(parts) if n not in group or group.get(n + 1) != group[n])
        return rest if len(parts) - 1 in group else rest[:len(rest) - end]

    def without(self, text):
        """The text with `(private)` in the place of each part that says something marked again; '' when nothing else is left of it."""
        if not self or not self._in(text): return text
        pieces = _SENTENCE.split(text)
        for at in range(0, len(pieces), 2):
            if not self._in(pieces[at]): continue
            lead = match.end() if (match := _STEP.match(pieces[at])) else 0; end = _END.search(pieces[at], lead).group()
            rest = self._cut(pieces[at][lead:], len(end))
            pieces[at] = pieces[at][:lead] + rest + end if rest != LEFT_OUT or lead else LEFT_OUT
        if self._in((rest := ''.join(pieces)).replace(LEFT_OUT, ' ')): return ''
        return rest if any(re.search(r'\w', _after_step(piece.replace(LEFT_OUT, ''))) for piece in pieces[::2]) else ''
