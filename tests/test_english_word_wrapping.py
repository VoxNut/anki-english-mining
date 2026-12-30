"""Check visible word glyphs rather than only the document's scroll width."""
import functools
import http.server
import json
import threading

from playwright.sync_api import sync_playwright

from test_english_mining import Handler, OUT, ROOT, render


def main():
    (OUT / '.test-pages').mkdir(exist_ok=True)
    note = json.loads((OUT / 'tests/fixtures/notes.json').read_text(encoding='utf-8'))['samples'][0]
    fields = {name: field['value'] for name, field in note['fields'].items()}
    sentence = 'The team found that families who used <b>door-to-door</b> service could travel together and get home earlier.'
    for side in ['front', 'back']:
        body = render((OUT / (side + '.html')).read_text(encoding='utf-8'),
                      dict(fields, Word='door-to-door', Sentence=sentence, Deck='English Mining', Tags=''))
        (OUT / '.test-pages' / f'sentence-{side}.html').write_text(
            '<!doctype html><meta charset="utf-8"><base href="/"><link rel="stylesheet" href="style.css">'
            '<body class="card nightMode"><div id="qa">' + body + '</div>', encoding='utf-8')
    words = ['under your breath', 'transcontinental', 'pneumonoultramicroscopicsilicovolcanoconiosis', 'pigeonhole']
    for index, word in enumerate(words):
        for side in ['front', 'back']:
            body = render((OUT / (side + '.html')).read_text(encoding='utf-8'), dict(fields, Word=word, Deck='English Mining', Tags=''))
            (OUT / '.test-pages' / f'wrap-{index}-{side}.html').write_text(
                '<!doctype html><meta charset="utf-8"><base href="/"><link rel="stylesheet" href="style.css"><body class="card nightMode">' + body,
                encoding='utf-8')
            if word == 'transcontinental':
                (OUT / '.test-pages' / f'ipad-{side}.html').write_text(
                    '<!doctype html><html class="ipad mobile"><meta charset="utf-8"><base href="/"><link rel="stylesheet" href="style.css"><body class="card nightMode"><div id="qa">' + body + '</div>',
                    encoding='utf-8')
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Handler, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    checks = 0
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        for side in ['front', 'back']:
            page.goto(f'http://127.0.0.1:{server.server_port}/.test-pages/sentence-{side}.html')
            if side == 'front':
                page.locator('#word:visible').click()
                page.wait_for_timeout(350)
            for width in [1380, 820, 496, 360, 320]:
                page.set_viewport_size({'width':width, 'height':1000})
                result = page.locator('#sentence').evaluate("""el => {
                  const range = new Range();
                  range.selectNodeContents(el.querySelector('b'));
                  const compound = range.getBoundingClientRect();
                  const text = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
                  const lines = new Set();
                  while (text.nextNode()) {
                    const node = text.currentNode;
                    for (const match of node.data.matchAll(/home|earlier/g)) {
                      range.setStart(node, match.index);
                      range.setEnd(node, match.index + match[0].length);
                      lines.add(Math.round(range.getBoundingClientRect().top));
                    }
                  }
                  const wrapper = el.closest('#sentence-wrapper');
                  return {whole: compound.height <= parseFloat(getComputedStyle(el).lineHeight) + 1,
                    ending: lines.size, clipped: wrapper && wrapper.scrollHeight > wrapper.clientHeight + 1,
                    overflow: el.scrollWidth > el.clientWidth + 1 || document.documentElement.scrollWidth > innerWidth};
                }""")
                assert result['whole'] and not result['clipped'] and not result['overflow'], (width, side, result)
                if width >= 820:
                    assert result['ending'] == 1, (width, side, 'Isolated final word')
                checks += 1
        for width in [320, 360, 496, 820, 1380]:
            page.set_viewport_size({'width':width, 'height':1000})
            for index, word in enumerate(words):
                for side in ['front', 'back']:
                    page.goto(f'http://127.0.0.1:{server.server_port}/.test-pages/wrap-{index}-{side}.html')
                    page.evaluate('document.fonts.ready')
                    page.wait_for_timeout(80)
                    for theme in ['nord', 'focus']:
                        page.evaluate('(theme) => SenrenEnglishTheme.apply(theme)', theme)
                        page.wait_for_timeout(40)
                        result = page.evaluate('''side => {
                          const word = [...document.querySelectorAll('#word')].find(el=>el.getClientRects().length);
                          const text = side === 'back' ? word.querySelector('.ruby-base-word') : word;
                          const range = document.createRange(); range.selectNodeContents(text);
                          const bounds = word.getBoundingClientRect();
                          const box = word.closest('.background-box, .front, .back').getBoundingClientRect();
                          return {
                            text:text.textContent.trim(),
                            rects:[...range.getClientRects()].map(r=>({left:r.left,right:r.right,top:r.top,bottom:r.bottom})),
                            bounds:{left:Math.max(0,bounds.left,box.left),right:Math.min(innerWidth,bounds.right,box.right),top:box.top,bottom:box.bottom},
                            whiteSpace:getComputedStyle(text).whiteSpace,
                            overflow:document.documentElement.scrollWidth > innerWidth
                          };
                        }''', side)
                        assert result['text'] == word
                        assert result['whiteSpace'] == 'normal'
                        assert not result['overflow']
                        if ' ' not in word:
                            assert len({round(rect['top']) for rect in result['rects']}) == 1, (width, side, 'Word split across lines', result)
                        for rect in result['rects']:
                            assert rect['left'] >= result['bounds']['left'] - 1 and rect['right'] <= result['bounds']['right'] + 1, (width, side, theme, word, result)
                            assert rect['top'] >= result['bounds']['top'] - 5 and rect['bottom'] <= result['bounds']['bottom'] + 5, (width, side, theme, 'clipped vertically', result)
                        assert not errors, errors
                        checks += 5
                        if side == 'back' and word == 'pigeonhole':
                            for position in ['above', 'below']:
                                gap = page.evaluate('''position => {
                                  document.documentElement.style.setProperty('--english-reading-position', position);
                                  const word = document.querySelector('.ruby-base-word');
                                  const ipa = document.querySelector('.english-ipa');
                                  const range = document.createRange();
                                  range.selectNodeContents(word);
                                  const text = range.getBoundingClientRect();
                                  const reading = ipa.getBoundingClientRect();
                                  return position === 'above' ? text.top - reading.bottom : reading.top - text.bottom;
                                }''', position)
                                assert gap >= 3, (width, theme, position, 'IPA touches the word', gap)
                                checks += 1
                        if width == 360 and index == 0 and side == 'front' and theme == 'focus':
                            page.locator('#word:visible').click()
                            page.wait_for_timeout(350)
                            page.screenshot(path=str(OUT / 'preview-word-wrap-phone.png'))
        page.set_viewport_size({'width':360, 'height':1000})
        page.goto(f'http://127.0.0.1:{server.server_port}/.test-pages/wrap-1-front.html')
        page.evaluate('''() => {
          document.documentElement.style.setProperty('--english-word-size-base', '5rem');
          document.documentElement.style.setProperty('--english-serif', 'Arial, sans-serif');
        }''')
        page.wait_for_timeout(100)
        small_size = page.locator('#word:visible').evaluate('(el)=>parseFloat(getComputedStyle(el).fontSize)')
        page.set_viewport_size({'width':820, 'height':1000})
        page.wait_for_timeout(100)
        large_size = page.locator('#word:visible').evaluate('(el)=>parseFloat(getComputedStyle(el).fontSize)')
        assert large_size > small_size, 'Word did not grow after orientation/width change'
        page.evaluate("document.documentElement.style.setProperty('--english-word-size-base', '1rem')")
        page.wait_for_timeout(100)
        assert page.locator('#word:visible').evaluate('(el)=>el.style.fontSize') == '', 'Fitted font overrode a smaller typography setting'
        checks += 2
        for width in [820, 1180]:
            page.set_viewport_size({'width':width, 'height':1000})
            for side in ['front', 'back']:
                page.goto(f'http://127.0.0.1:{server.server_port}/.test-pages/ipad-{side}.html')
                assert page.evaluate('window.senrenEnglishWordResize === undefined'), 'iPad started the word fitter'
                page.evaluate('''() => {
                  const sentence = document.querySelector('#sentence');
                  sentence.style.fontSize = '16px';
                  const annotated = document.createElement('span');
                  annotated.style.fontSize = '16px';
                  annotated.innerHTML = '<ruby>example<rt style="font-size: 8px">annotation</rt></ruby>';
                  sentence.append(' ', annotated);
                  const prompt = sentence.closest('#sentence-wrapper');
                  if (prompt) {
                    prompt.classList.add('expanded');
                    prompt.style.maxHeight = '1px';
                  }
                }''')
                for theme in ['nord', 'focus']:
                    page.evaluate('(theme) => SenrenEnglishTheme.apply(theme)', theme)
                    sizes = []
                    widths = page.evaluate('''() => {
                      const qa = document.querySelector('#qa');
                      const card = qa.querySelector('.front, .back');
                      return ['', '55%', ''].map(width => {
                        qa.style.width = width;
                        return [qa.clientWidth, card.getBoundingClientRect().width];
                      });
                    }''')
                    assert widths[0] == widths[1] == widths[2], (width, side, theme, widths)
                    checks += 1
                    for scale in ['125%', '137.5%', '162.5%']:
                        page.evaluate('(scale) => document.documentElement.style.fontSize = scale', scale)
                        page.wait_for_timeout(50)
                        sizes.append(page.evaluate('''() => {
                          const word = [...document.querySelectorAll('#word')].find(el => el.getClientRects().length);
                          // Simulate inline size overrides from the reviewer or field markup.
                          word.style.fontSize = '16px';
                          const headword = word.querySelector('.ruby-base-word') || word;
                          headword.style.fontSize = '16px';
                          const sentence = document.querySelector('#sentence');
                          const glossary = document.querySelector('#glossary');
                          const size = el => parseFloat(getComputedStyle(el).fontSize);
                          const prompt = document.querySelector('#sentence-wrapper.expanded');
                          return {
                            fonts: [size(headword), size(sentence), size(sentence.lastElementChild), size(sentence.querySelector('rt')), size(glossary || document.documentElement)],
                            clipped: prompt && prompt.clientHeight < prompt.scrollHeight,
                            overflow: document.documentElement.scrollWidth > innerWidth
                          };
                        }'''))
                    baseline = sizes[0]['fonts']
                    assert baseline[0] > baseline[1] > baseline[4], (width, side, theme, baseline)
                    for result, expected_growth in zip(sizes, [1, 1.1, 1.3]):
                        actual = result['fonts']
                        glossary_growth = actual[4] / baseline[4]
                        assert abs(glossary_growth - expected_growth) < .002
                        assert all(abs(value / original - glossary_growth) < .002 for value, original in zip(actual, baseline))
                        assert actual[1] == actual[2] and actual[3] == actual[1] / 2
                        assert not result['clipped'] and not result['overflow'], (width, side, theme, result)
                        checks += 3
        browser.close()
    server.shutdown()
    print(f'PASS: {checks} word wrapping, visible-glyph, and iPad review-scale checks')


if __name__ == '__main__':
    main()
