import os
from datetime import timedelta
from urllib.parse import (
    quote_plus,
)

import httpx
from django.utils.timezone import now

if __name__ == '__main__':
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'radio2playlist.settings')
    import django
    django.setup()


from radio2playlist.models import (
    Artist,
    Playlist,
    PlaylistItem,
    Show,
    Station,
    Track,
)

SPOTIFY_AUTH_URL = 'https://accounts.spotify.com/api/token'
SPOTIFY_API_URL = 'https://api.spotify.com/v1/'
RADIO2PLAYLIST_USER = 'ojp99mqauro8g0rewqdwgkc3h'

replacements = {
    ('Kenny Loggins', 'Dangerzone'): ('Kenny Loggins', 'Danger zone'),
    ('Pink and Willow Sage Hart', 'Cover Me In Sunshine'): ('Pink', 'Cover Me In Sunshine'),
    ('Meat Loaf ( ) Cher', 'Dead Ringer For Love'): ('Meat loaf', 'Dead Ringer For Love'),
    ('Abba', 'Dreamworld'): ('Abba', 'Dream world'),
    ('Ulf Lundell', 'Jag vill ha dig'): ('Ulf Lundell', 'Jag vill ha dej'),
    ('Timbuktu', 'Alla Vill Till Himlen Men Ingen Vill Dö'): ('Timbuktu', 'Alla Vill Till himmelen Men Ingen Vill Dö'),
    ('Orup', 'Jag Blir Heller Jagad Av Vargar'): ('Orup', 'Jag Blir Hellre Jagad Av Vargar'),
    ('Martin Stenmarck', '7milakliv'): ('Martin Stenmarck', 'Sjumilakliv'),
    ('Margeret', 'Cool Me Down'): ('Margaret', 'Cool Me Down'),
}


def scrape():
    station_codes = [x.code for x in Station.objects.all()]
    url = 'https://listenapi.planetradio.co.uk/api9.2/stations_nowplaying/SE?premium=1&_o=exactly&' + '&'.join([f'StationCode%5B%5D={x}' for x in station_codes])
    data = httpx.get(
        url=url,
        headers={
            'Pragma': 'no-cache',
            'Accept': 'application/json, text/plain, */*',
            'Origin': 'https://radioplay.se',
            'Cache-Control': 'no-cache',
            'Accept-Language': 'en-us',
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, li, Gecko) Version/14.1.2 Safari/605.1.15',
            'Referer': 'https://radioplay.se/',
        }
    ).json()

    for x in data:
        if not x:
            # The feed has an empty entry for a station that reports nothing at the moment
            continue
        station, _ = Station.objects.get_or_create(code=x['stationCode'])
        show, _ = Show.objects.get_or_create(
            name=x['stationOnAir']['episodeTitle'],
            station=station,
            defaults=dict(
                description=x['stationOnAir']['episodeDescription'],
            ),
        )
        artist_name = x['stationNowPlaying']['nowPlayingArtist']
        if not artist_name:
            continue
        track_name = x['stationNowPlaying']['nowPlayingTrack']
        if not track_name:
            continue
        artist, _ = Artist.objects.get_or_create(name=artist_name)
        track, _ = Track.objects.get_or_create(name=track_name, artist=artist)
        playlist, _ = Playlist.objects.get_or_create(show=show, start_time=x['stationOnAir']['episodeStart'])
        playlist_item, _ = PlaylistItem.objects.get_or_create(playlist=playlist, track=track, start_time=x['stationNowPlaying']['nowPlayingTime'])


def sanitize(name):
    return name.replace("'", '').replace('´', '')


def get_client_credentials():
    """
    Returns None when Spotify is not configured at all, so the whole Spotify
    half of this module can quietly do nothing.
    """
    client_id = os.environ.get('DOKKU_SPOTIFY_CLIENT_ID')
    client_secret = os.environ.get('DOKKU_SPOTIFY_SECRET')
    if not client_id or not client_secret:
        return None
    return client_id, client_secret


def get_access_token():
    credentials = get_client_credentials()
    if credentials is None:
        return None
    client_id, client_secret = credentials

    auth_response = httpx.post(SPOTIFY_AUTH_URL, data={
        'grant_type': 'client_credentials',
        'client_id': client_id,
        'client_secret': client_secret,
    })
    auth_response.raise_for_status()
    return auth_response.json()['access_token']


def spotify_search(access_token, q):
    headers = {
        'Authorization': f'Bearer {access_token}',
        'Content-Type': 'application/json',
    }
    print(f'   {q}')
    r = httpx.get(f'{SPOTIFY_API_URL}search?type=track&q={quote_plus(q)}', headers=headers)
    try:
        return r.json()['tracks']['items']
    except KeyError:
        return []


def backfill_spotify_ids():
    access_token = get_access_token()
    if access_token is None:
        return

    def search(artist_name, track_name):
        search_string = f'artist:"{artist_name}" track:"{sanitize(track_name)}"'
        return spotify_search(access_token, search_string)

    def search_freetext(artist_name, track_name):
        search_string = f'{artist_name} {sanitize(track_name)}'
        return spotify_search(access_token, search_string)

    for track in Track.objects.filter(spotify_uri=None).order_by('?')[:10]:
        artist_name = track.artist.name
        if artist_name == 'Pink' or artist_name.startswith('Pink '):
            artist_name = artist_name.replace('Pink', 'P!nk')

        if track.name.endswith('-3.00'):
            track.name = track.name[:-len('-3.00')]

        print(artist_name, ' - ', track.name)

        if (artist_name, track.name) in replacements:
            artist_name, track.name = replacements[(artist_name, track.name)]

        items = search(artist_name, track.name)
        if not items and ' and ' in track.artist.name:
            items = search(artist_name.replace(' and ', '&'), track.name)
        if not items and ' and ' in track.artist.name:
            items = search(artist_name.partition(' and ')[0], track.name)
        if not items and ' and ' in track.artist.name:
            items = search(artist_name.partition(' and ')[-1], track.name)
        if not items and ' ft. ' in track.artist.name:
            items = search(artist_name.partition(' ft. ')[-1], track.name)
        if not items and ' ft. ' in track.artist.name:
            items = search(artist_name.partition(' ft. ')[0], track.name)
        if not items:
            items = search_freetext(artist_name, track.name)
        for t in items:
            track.spotify_uri = t['uri']
            track.spotify_url = t['href']
            track.save()
            print('     FOUND!')
            break


def get_user_access_token():
    """
    Access token for the RADIO2PLAYLIST_USER account itself, as opposed to
    get_access_token() which is only good for public reads like search.

    Returns None when no refresh token is configured, which is the normal
    state until someone has run authorize_setup.py.
    """
    refresh_token = os.environ.get('DOKKU_SPOTIFY_REFRESH_TOKEN')
    credentials = get_client_credentials()
    if not refresh_token or credentials is None:
        return None
    client_id, client_secret = credentials

    auth_response = httpx.post(SPOTIFY_AUTH_URL, data={
        'grant_type': 'refresh_token',
        'refresh_token': refresh_token,
        'client_id': client_id,
        'client_secret': client_secret,
    })
    auth_response.raise_for_status()
    return auth_response.json()['access_token']


def playlist_track_uris(playlist):
    uris = []
    for item in playlist.songs.exclude(track__spotify_uri=None).select_related('track').order_by('start_time'):
        if item.track.spotify_uri not in uris:
            uris.append(item.track.spotify_uri)
    return uris


def create_playlists():
    access_token = get_user_access_token()
    if access_token is None:
        return

    headers = {
        'Authorization': f'Bearer {access_token}',
        'Content-Type': 'application/json',
    }

    # Only playlists that are done airing, and that have at least one track we
    # could actually resolve on Spotify. The rest are skipped by the query, so
    # they cost nothing to re-check on the next run.
    playlists = (
        Playlist.objects
        .filter(start_time__lt=now() - timedelta(days=1), spotify_uri=None)
        .filter(songs__track__spotify_uri__isnull=False)
        .distinct()
        .order_by('start_time')
    )

    for playlist in playlists[:10]:
        uris = playlist_track_uris(playlist)
        if not uris:
            continue

        print(f'{playlist} - {len(uris)} tracks')

        r = httpx.post(
            f'{SPOTIFY_API_URL}users/{RADIO2PLAYLIST_USER}/playlists',
            headers=headers,
            json=dict(
                name=f'{playlist.show.name} {playlist.start_time:%Y-%m-%d}',
                description=f'{playlist.show.name}, as aired {playlist.start_time:%Y-%m-%d %H:%M}.',
                public=True,
            ),
        )
        r.raise_for_status()
        data = r.json()

        # Save before adding tracks, so a failure below can't make us create a
        # second copy of this playlist on the next run.
        playlist.spotify_uri = data['uri']
        playlist.spotify_url = data['external_urls']['spotify']
        playlist.save()

        for i in range(0, len(uris), 100):
            r = httpx.post(
                f'{SPOTIFY_API_URL}playlists/{data["id"]}/tracks',
                headers=headers,
                json=dict(uris=uris[i:i + 100]),
            )
            r.raise_for_status()

        print(f'     CREATED! {playlist.spotify_url}')


if __name__ == '__main__':
    scrape()
    backfill_spotify_ids()
    create_playlists()
