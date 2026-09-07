"""
One-time setup: authorize this app against the radio2playlist Spotify account.

Run locally (not on the server), with DOKKU_SPOTIFY_CLIENT_ID and
DOKKU_SPOTIFY_SECRET set. A browser window opens for you to log in as the
radio2playlist user. Then set the refresh token it prints on the server:

    dokku config:set radio2playlist DOKKU_SPOTIFY_REFRESH_TOKEN=<token>

Until that is set, create_playlists() in tasks.py is a no-op.

The redirect URI below must also be listed in the app settings at
https://developer.spotify.com/dashboard.
"""
import os

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'radio2playlist.settings')
import django
django.setup()

os.environ['SPOTIPY_REDIRECT_URI'] = 'http://localhost:8001'
os.environ['SPOTIPY_CLIENT_ID'] = os.environ['DOKKU_SPOTIFY_CLIENT_ID']
os.environ['SPOTIPY_CLIENT_SECRET'] = os.environ['DOKKU_SPOTIFY_SECRET']

import spotipy
from spotipy.oauth2 import SpotifyOAuth

from radio2playlist.tasks import RADIO2PLAYLIST_USER

# Enough to create public playlists and add tracks to them, and nothing more.
SCOPE = 'playlist-modify-public'


def main():
    auth_manager = SpotifyOAuth(scope=SCOPE)
    sp = spotipy.Spotify(auth_manager=auth_manager)

    try:
        who = sp.me()['id']
    except Exception as e:
        # Not fatal, the token is still good for what tasks.py needs.
        print(f'Could not read the logged in account ({e}).')
        who = None

    if who is not None and who != RADIO2PLAYLIST_USER:
        print(f'WARNING: logged in as {who}, expected {RADIO2PLAYLIST_USER}.')
        print('Delete the .cache file and log in as the right account.')
        return

    token = auth_manager.cache_handler.get_cached_token()
    print()
    print(f'Authorized as {who or "unknown account"}.')
    print()
    print('Set this on the server:')
    print()
    print(f'    dokku config:set radio2playlist DOKKU_SPOTIFY_REFRESH_TOKEN={token["refresh_token"]}')
    print()
    print('The .cache file this wrote is gitignored, but it also holds the')
    print('refresh token, so delete it when you are done.')


if __name__ == '__main__':
    main()
