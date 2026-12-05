"""Final two Qom photos for the existing weather-bot cycle."""
from pathlib import Path
from tempfile import TemporaryDirectory

from .gfs_point_forecast import download, icon
from .poster import poster
from .pbl_detail import render


def send_final_photos(send_media):
    weather = download(34.6797222222, 50.92)
    days = weather['daily']['time']
    period = f'{days[0]} تا {days[-1]}'
    with TemporaryDirectory(prefix='qom-point-') as tmp:
        pbl = Path(tmp) / 'pbl_detail.png'
        outlook = Path(tmp) / 'forecast_poster.png'
        if not render(weather, weather, pbl, 'Qom'):
            raise ValueError('No usable boundary-layer wind profiles')
        font = Path(__file__).parent / 'fonts' / 'NotoNastaliqUrdu.ttf'
        poster(weather, 'Qom', outlook, icon, nastaliq=font)
        send_media('sendPhoto', 'photo', str(pbl), f'قم | ارتفاع لایهٔ مرزی، باد انتقالی و نرخ تهویه\n{period}')
        send_media('sendPhoto', 'photo', str(outlook), f'قم | پوستر پیش‌بینی پنج‌روزه\n{period}')
