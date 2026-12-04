"""Forecast-only capture and compact, aspect-preserving city posters."""
from PIL import Image, ImageDraw, ImageFont, ImageOps

LABELS = {'fc10': 'Foreca · 10 days', 'yr_table': 'Yr · Daily table',
          'yr_graph': 'Yr · Graph', 'wf': 'Weather-Forecast',
          'ecmwf': 'ECMWF · ENS'}


def capture_panel(page, kind, path):
    selectors = {'fc10': '.item.daily .dayContainer',
                 'yr_table': '.forecast-page__table, .daily-weather-list',
                 'yr_graph': '.meteogram, .forecast-page__graph'}
    try:
        if kind == 'fc10':
            page.add_style_tag(content='''.item.daily .dayContainer {display:grid!important;
                grid-template-columns:repeat(5,minmax(0,1fr))!important;height:auto!important}
                .dayContainer .day-container {width:auto!important;max-width:none!important}''')
        for selector in selectors[kind].split(', '):
            for el in page.locator(selector).all():
                box = el.bounding_box()
                if box and box['width'] > 120 and box['height'] > 80:
                    el.screenshot(path=path, timeout=8000)
                    return
    except Exception as exc:
        print(f'Crop fallback ({kind}): {exc}')
    # Preserve the original viewport capture when site markup changes.
    page.screenshot(path=path)


def make_poster(city, paths, output):
    images = {}
    for key, path in paths.items():
        try:
            with Image.open(path) as src:
                images[key] = src.convert('RGB')
        except (OSError, ValueError) as exc:
            print(f'{city}: {key}: {exc}')
    if not images:
        raise ValueError('هیچ تصویر تازه‌ای موجود نیست')
    title = ImageFont.truetype('DejaVuSans.ttf', 60)
    label = ImageFont.truetype('DejaVuSans.ttf', 27)
    width, margin, gap = 1800, 28, 24
    rows, y = [], 124
    for keys, max_h in [(('fc10',), 860), (('yr_table', 'yr_graph'), 660),
                        (('wf', 'ecmwf'), 830)]:
        keys = [k for k in keys if k in images]
        if not keys:
            continue
        inner = width - 2 * margin
        boxes = [inner] if len(keys) == 1 else [(inner-gap)//2, (inner-gap)//2]
        if keys == ['wf', 'ecmwf']:
            boxes = [int((inner-gap)*0.59), inner-gap-int((inner-gap)*0.59)]
        thumbs = [ImageOps.contain(images[k], (w-24, max_h), Image.Resampling.LANCZOS)
                  for k, w in zip(keys, boxes)]
        h = max(im.height for im in thumbs) + 68
        rows.append((y, h, keys, boxes, thumbs))
        y += h + gap
    canvas = Image.new('RGB', (width, y), '#e8f0ef')
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, width, 100), fill='#153b50')
    draw.text((width//2, 50), 'پیش‌بینی هوا | ' + city, font=title, anchor='mm', fill='white', direction='rtl')
    for top, h, keys, boxes, thumbs in rows:
        x = margin
        for k, w, thumb in zip(keys, boxes, thumbs):
            draw.rounded_rectangle((x, top, x+w, top+h), 12, fill='white', outline='#c2d3d3', width=2)
            draw.text((x+16, top+10), LABELS[k], font=label, fill='#16536c')
            canvas.paste(thumb, (x+(w-thumb.width)//2, top+52+(h-64-thumb.height)//2))
            x += w + gap
    canvas.save(output, quality=92, optimize=True, subsampling=0)
    return [label for k, label in LABELS.items() if k not in images]
