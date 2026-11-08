"""Use explicit U.S. state qualifiers in a place's own source evidence."""
import re

STATE_NAMES = dict(pair.split(':', 1) for pair in (
    'AL:Alabama|AK:Alaska|AZ:Arizona|AR:Arkansas|CA:California|CO:Colorado|'
    'CT:Connecticut|DE:Delaware|DC:District of Columbia|FL:Florida|GA:Georgia|'
    'HI:Hawaii|ID:Idaho|IL:Illinois|IN:Indiana|IA:Iowa|KS:Kansas|KY:Kentucky|'
    'LA:Louisiana|ME:Maine|MD:Maryland|MA:Massachusetts|MI:Michigan|MN:Minnesota|'
    'MS:Mississippi|MO:Missouri|MT:Montana|NE:Nebraska|NV:Nevada|NH:New Hampshire|'
    'NJ:New Jersey|NM:New Mexico|NY:New York|NC:North Carolina|ND:North Dakota|'
    'OH:Ohio|OK:Oklahoma|OR:Oregon|PA:Pennsylvania|RI:Rhode Island|SC:South Carolina|'
    'SD:South Dakota|TN:Tennessee|TX:Texas|UT:Utah|VT:Vermont|VA:Virginia|'
    'WA:Washington|WV:West Virginia|WI:Wisconsin|WY:Wyoming|PR:Puerto Rico|'
    'GU:Guam|VI:Virgin Islands|AS:American Samoa|MP:Northern Mariana Islands'
).split('|'))
NAME_PATTERN = '|'.join(re.escape(name) for name in sorted(STATE_NAMES.values(), key=len, reverse=True))
CODES = re.compile(r',\s*(' + '|'.join(STATE_NAMES) + r')\s*(?=[,\n\d]|$)')


def qualified_lookup(place):
    query = place.get('lookup_name') or place['mention']
    if ',' in query:
        return query
    evidence = place['evidence']
    states = set()
    # Names must qualify this place, not an agency elsewhere in the paragraph.
    # "Missouri River" by itself does not establish Missouri state context.
    for mention in re.finditer(re.escape(place['mention']), evidence, re.I):
        tail = evidence[mention.end():]
        match = re.match(r'\s*(?:,\s*|in\s+|\s+)(' + NAME_PATTERN + r')\b', tail, re.I)
        if match:
            states.add(match.group(1).casefold())
    # Federal Register EIS lists encode agency/state in the record header.
    # Restrict it to this EIS entry rather than borrowing another entry's state.
    for entry in re.split(r'(?=EIS\s+No\.)', evidence):
        if re.search(r'EIS\s+No\.', entry) and place['mention'] in entry:
            header = entry.split('\n', 1)[0]
            states.update(STATE_NAMES[match.group(1)].casefold() for match in CODES.finditer(header))
    if len(states) == 1:
        name = next(name for name in STATE_NAMES.values() if name.casefold() in states)
        if query.casefold() != name.casefold():
            return query + ', ' + name
    return query
