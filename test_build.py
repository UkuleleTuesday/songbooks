#!/usr/bin/env python3
"""Test script for build functionality."""

import os
import json
import pytest
import requests_mock

import yaml
from unittest.mock import MagicMock

# Import functions from build.py for testing
from datetime import date, datetime, timedelta, timezone

from build import (
    get_buymeacoffee_stats,
    get_buymeacoffee_subscriptions,
    render_index,
    get_overrides,
    get_latest_edition_info,
    list_edition_names,
    resolve_publish_meta,
    discover_editions,
    content_updated_at,
    sort_editions,
    partition_editions,
    parse_featured_until,
    parse_timestamp,
    write_redirects,
    create_session_with_retry,
    get_edition_changes,
    build_changelog,
    format_changelog_date,
    song_sheet_url,
    get_book_details,
    build_feed,
    write_feed,
)
import build


@pytest.fixture
def test_env():
    """Test environment variables fixture."""
    return {
        'GCS_BUCKET': 'test-bucket',
        'BUYMEACOFFEE_API_TOKEN': 'test-token'
    }




@pytest.fixture
def sample_files():
    """Sample songbook files fixture."""
    return [
        {
            'title': 'Test Songbook',
            'subject': 'Folk Songs',
            'url': 'https://example.com/test.pdf',
            'preview_image': 'previews/test.png'
        }
    ]


@pytest.fixture
def sample_supporter_stats():
    """Sample supporter statistics fixture."""
    return {
        'total_amount': 500,
        'supporter_count': 25,
        'currency': '€'
    }

def test_get_buymeacoffee_stats_pagination(requests_mock):
    """Test Buy Me a Coffee API pagination."""
    # Set environment variable for this test
    os.environ['BUYMEACOFFEE_API_TOKEN'] = 'test-token'
    
    # Mock API responses for multiple pages
    base_url = 'https://developers.buymeacoffee.com/api/v1/supporters'
    
    # Page 1 - full page (50 supporters)
    page1_data = {
        'data': [
            {'support_coffees': '5', 'support_coffee_price': '3'},
            {'support_coffees': '2', 'support_coffee_price': '5'},
        ] * 25,  # 50 supporters total (25 * 2)
        'last_page': 2,
        'next_page_url': f'{base_url}?page=2'
    }
    requests_mock.get(
        f'{base_url}?page=1&per_page=50',
        json=page1_data,
        status_code=200
    )
    
    # Page 2 - partial page (indicates end)
    page2_data = {
        'data': [
            {'support_coffees': '10', 'support_coffee_price': '3'},
            {'support_coffees': '1', 'support_coffee_price': '4'},
        ],
        'last_page': 2,
        'next_page_url': None
    }
    requests_mock.get(
        f'{base_url}?page=2&per_page=50',
        json=page2_data,
        status_code=200
    )
    
    try:
        result = get_buymeacoffee_stats()
        
        # Verify pagination worked
        assert len(requests_mock.request_history) == 2
        
        # Check first request parameters
        first_request = requests_mock.request_history[0]
        assert 'page=1' in first_request.url
        assert 'per_page=50' in first_request.url
        
        # Check second request parameters  
        second_request = requests_mock.request_history[1]
        assert 'page=2' in second_request.url
        assert 'per_page=50' in second_request.url
        
        # Verify calculations
        # Page 1: 25 * (5*3 + 2*5) = 25 * 25 = 625
        # Page 2: 10*3 + 1*4 = 34
        # Total: 625 + 34 = 659
        assert result['total_amount'] == 659
        assert result['supporter_count'] == 52
        assert result['currency'] == '€'
    finally:
        # Clean up environment variable
        if 'BUYMEACOFFEE_API_TOKEN' in os.environ:
            del os.environ['BUYMEACOFFEE_API_TOKEN']

def test_get_buymeacoffee_stats_api_error(requests_mock):
    """Test Buy Me a Coffee API error handling."""
    # Set environment variable for this test
    os.environ['BUYMEACOFFEE_API_TOKEN'] = 'test-token'
    
    # Mock API to raise an exception
    base_url = 'https://developers.buymeacoffee.com/api/v1/supporters'
    requests_mock.get(
        f'{base_url}?page=1&per_page=50',
        exc=Exception("Network error")
    )
    
    try:
        result = get_buymeacoffee_stats()
        
        # Failure returns None; the caller falls back to cache/default
        assert result is None
    finally:
        # Clean up environment variable
        if 'BUYMEACOFFEE_API_TOKEN' in os.environ:
            del os.environ['BUYMEACOFFEE_API_TOKEN']

def test_get_buymeacoffee_stats_no_token():
    """Test Buy Me a Coffee when no API token is provided."""
    # Ensure no token is set
    if 'BUYMEACOFFEE_API_TOKEN' in os.environ:
        del os.environ['BUYMEACOFFEE_API_TOKEN']
    
    result = get_buymeacoffee_stats()
    
    # Failure returns None; the caller falls back to cache/default
    assert result is None

def test_get_buymeacoffee_stats_invalid_data(requests_mock):
    """Test Buy Me a Coffee API with invalid data types."""
    # Set environment variable for this test
    os.environ['BUYMEACOFFEE_API_TOKEN'] = 'test-token'
    
    # Mock API response with invalid data
    base_url = 'https://developers.buymeacoffee.com/api/v1/supporters'
    invalid_data = {
        'data': [
            {'support_coffees': 'invalid', 'support_coffee_price': '3'},
            {'support_coffees': '2', 'support_coffee_price': 'also_invalid'},
            {'support_coffees': '5', 'support_coffee_price': '4'},  # Valid entry
        ]
    }
    requests_mock.get(
        f'{base_url}?page=1&per_page=50',
        json=invalid_data,
        status_code=200
    )
    
    try:
        result = get_buymeacoffee_stats()
        
        # Should only count the valid entry: 5 * 4 = 20
        assert result['total_amount'] == 20
        assert result['supporter_count'] == 3  # All entries counted for supporter count
    finally:
        # Clean up environment variable
        if 'BUYMEACOFFEE_API_TOKEN' in os.environ:
            del os.environ['BUYMEACOFFEE_API_TOKEN']

def test_render_index(sample_files, sample_supporter_stats):
    """Test HTML template rendering."""
    # Render template
    html = render_index(
        sample_files, 
        last_updated='2024-01-01T12:00:00Z',
        base_url='https://test.example.com',
        supporter_stats=sample_supporter_stats
    )
    
    # Basic checks
    assert 'Test Songbook' in html
    assert 'Folk Songs' in html
    assert '€500' in html
    assert '25 supporters' in html
    assert '<!DOCTYPE html' in html
    assert "What's new" not in html
    
    # Check that email link is replaced with contact form link
    assert 'mailto:contact@ukuleletuesday.ie' not in html
    assert 'https://www.ukuleletuesday.ie/contact-us/' in html

    # No more_files -> no "Show all songbooks" section
    assert 'all-songbooks' not in html


def test_render_index_sections(sample_files, sample_supporter_stats):
    """Featured books fill the main grid; more_files go under Show all."""
    more_files = [
        {
            'title': 'Archived Songbook',
            'subject': 'Old Favourites',
            'url': 'https://example.com/archive.pdf',
            'preview_image': 'previews/archive.png'
        },
        {
            'title': 'Another Old Book',
            'url': 'https://example.com/older.pdf',
            'preview_image': 'previews/older.png'
        },
    ]
    html = render_index(
        sample_files,
        more_files=more_files,
        supporter_stats=sample_supporter_stats
    )
    assert 'Test Songbook' in html
    assert 'Archived Songbook' in html
    assert '<details class="all-songbooks">' in html
    assert 'Show all songbooks (2 more)' in html
    # The archived books render after the expander summary
    assert html.index('Show all songbooks') < html.index('Archived Songbook')


def test_render_index_updated_line_and_badge(sample_supporter_stats):
    """Per-card updated date renders, and the badge only when recent."""
    files = [
        {
            'title': 'Fresh Book',
            'url': 'https://example.com/fresh.pdf',
            'preview_image': 'previews/fresh.png',
            'updated_at': '2026-08-22T12:00:00+00:00',
            'updated_display': '22 Aug 2026',
            'recently_updated': True,
        },
        {
            'title': 'Settled Book',
            'url': 'https://example.com/settled.pdf',
            'preview_image': 'previews/settled.png',
            'updated_at': '2026-06-09T12:00:00+00:00',
            'updated_display': '9 Jun 2026',
            'recently_updated': False,
        },
    ]
    html = render_index(files, supporter_stats=sample_supporter_stats)
    assert '<time datetime="2026-08-22T12:00:00+00:00">22 Aug 2026</time>' in html
    assert '<time datetime="2026-06-09T12:00:00+00:00">9 Jun 2026</time>' in html
    # Exactly one badge: the recently updated book's
    assert html.count('<span class="card-badge">Updated</span>') == 1

def test_get_overrides(tmp_path):
    """Test reading the optional editions.yml overrides file."""
    path = tmp_path / 'editions.yml'

    # Missing file -> no overrides
    assert get_overrides(str(path)) == {}

    # Empty overrides map -> no overrides
    path.write_text('overrides: {}\n')
    assert get_overrides(str(path)) == {}

    # Empty file -> no overrides
    path.write_text('')
    assert get_overrides(str(path)) == {}

    # Populated file: valid entries parsed, invalid ones dropped
    path.write_text(
        'overrides:\n'
        '  pulled-book:\n'
        '    visibility: unlisted\n'
        '  promoted-book:\n'
        '    visibility: public\n'
        '    pinned: true\n'
        '  special-book:\n'
        '    featured_until: 2026-10-27\n'
        '  bad-featured-until:\n'
        '    featured_until: next tuesday\n'
        '  bad-visibility:\n'
        '    visibility: secret\n'
        '  not-a-dict: unlisted\n'
    )
    assert get_overrides(str(path)) == {
        'pulled-book': {'visibility': 'unlisted'},
        'promoted-book': {'visibility': 'public', 'pinned': True},
        'special-book': {'featured_until': date(2026, 10, 27)},
    }


def test_list_edition_names():
    """Top-level bucket prefixes become edition names, sorted, slash stripped."""
    mock_bucket = MagicMock()
    page1 = MagicMock()
    page1.prefixes = {'current/', 'complete/'}
    page2 = MagicMock()
    page2.prefixes = {'ukulele-hooley-2026/'}
    mock_bucket.client.list_blobs.return_value.pages = iter([page1, page2])

    assert list_edition_names(mock_bucket) == ['complete', 'current', 'ukulele-hooley-2026']
    mock_bucket.client.list_blobs.assert_called_once_with(mock_bucket, prefix='', delimiter='/')


def test_resolve_publish_meta():
    """Precedence: editions.yml override > latest.json > defaults."""
    # latest.json values are used as-is
    meta = resolve_publish_meta({'visibility': 'public', 'pinned': True, 'featured_until': '2026-10-27'})
    assert meta == {'visibility': 'public', 'pinned': True, 'featured_until': date(2026, 10, 27)}

    # A latest.json without publish metadata (predates the feature) is unlisted
    unlisted = {'visibility': 'unlisted', 'pinned': False, 'featured_until': None}
    assert resolve_publish_meta({'pdf_filename': 'x.pdf'}) == unlisted
    assert resolve_publish_meta(None) == unlisted

    # An unknown visibility value is also treated as unlisted
    assert resolve_publish_meta({'visibility': 'secret'})['visibility'] == 'unlisted'

    # Overrides win over latest.json, for either field independently
    meta = resolve_publish_meta(
        {'visibility': 'public', 'pinned': False},
        {'visibility': 'unlisted'},
    )
    assert meta == unlisted
    meta = resolve_publish_meta(
        {'visibility': 'unlisted', 'pinned': False, 'featured_until': None},
        {'visibility': 'public', 'pinned': True, 'featured_until': date(2026, 10, 27)},
    )
    assert meta == {'visibility': 'public', 'pinned': True, 'featured_until': date(2026, 10, 27)}


def test_discover_editions_skips_bad_prefixes():
    """Prefixes without a usable latest.json (e.g. stray folders) are skipped."""
    latest_by_name = {
        'current/latest.json': json.dumps({
            'pdf_filename': 'current.pdf', 'visibility': 'public', 'pinned': True, 'featured_until': '2026-10-27',
        }),
        'stray-folder/latest.json': None,  # no latest.json at all
        'broken/latest.json': 'not-json{',
        'no-pdf/latest.json': json.dumps({'manifest_filename': 'm.json'}),
    }
    mock_bucket = MagicMock()
    mock_bucket.name = 'test-bucket'
    page = MagicMock()
    page.prefixes = {'current/', 'stray-folder/', 'broken/', 'no-pdf/'}
    mock_bucket.client.list_blobs.return_value.pages = iter([page])

    def blob_for(blob_name):
        blob = MagicMock()
        content = latest_by_name.get(blob_name)
        if content is None:
            blob.download_as_text.side_effect = Exception('Not Found')
        else:
            blob.download_as_text.return_value = content
        return blob

    mock_bucket.blob.side_effect = blob_for

    editions = discover_editions(mock_bucket, {'current': {'visibility': 'public'}})
    assert [e['name'] for e in editions] == ['current']
    assert editions[0]['visibility'] == 'public'
    assert editions[0]['pinned'] is True
    assert editions[0]['featured_until'] == date(2026, 10, 27)
    assert editions[0]['latest']['pdf_filename'] == 'current.pdf'


def test_parse_timestamp():
    """ISO timestamps parse to aware UTC datetimes; garbage parses to None."""
    dt = parse_timestamp('2026-06-09T12:00:00Z')
    assert dt == datetime(2026, 6, 9, 12, 0, tzinfo=timezone.utc)
    # Naive timestamps are assumed UTC
    assert parse_timestamp('2026-06-09T12:00:00').tzinfo == timezone.utc
    assert parse_timestamp(None) is None
    assert parse_timestamp('') is None
    assert parse_timestamp('not-a-date') is None


def test_content_updated_at():
    """The update signal is the newest real content change, not generated_at."""
    latest_info = {'generated_at': '2026-08-24T09:00:00Z'}

    # Newest entry with added/removed songs wins; empty entries are skipped
    changes = {'entries': [
        {'generated_at': '2026-08-23T09:00:00Z', 'added': [], 'removed': []},
        {'generated_at': '2026-06-09T12:00:00Z', 'added': ['Song - Artist'], 'removed': []},
        {'generated_at': '2026-06-02T12:00:00Z', 'added': [], 'removed': ['Old - Artist']},
    ]}
    assert content_updated_at(changes, latest_info) == datetime(2026, 6, 9, 12, 0, tzinfo=timezone.utc)

    # No content entries at all -> fall back to latest.json generated_at
    assert content_updated_at({'entries': []}, latest_info) == datetime(2026, 8, 24, 9, 0, tzinfo=timezone.utc)
    assert content_updated_at(None, latest_info) == datetime(2026, 8, 24, 9, 0, tzinfo=timezone.utc)

    # Nothing parseable anywhere -> None
    assert content_updated_at(None, {'generated_at': 'garbage'}) is None
    assert content_updated_at(None, None) is None


def _edition(name, pinned=False, updated_dt=None, featured_until=None):
    return {'edition_name': name, 'pinned': pinned, 'updated_dt': updated_dt, 'featured_until': featured_until}


def test_parse_featured_until():
    """YAML dates and ISO strings parse; anything else is None."""
    assert parse_featured_until(date(2026, 10, 27)) == date(2026, 10, 27)
    assert parse_featured_until('2026-10-27') == date(2026, 10, 27)
    assert parse_featured_until(None) is None
    assert parse_featured_until('') is None
    assert parse_featured_until('next tuesday') is None
    assert parse_featured_until(20261027) is None


def test_sort_editions():
    """Pinned first (by name), then most recently updated, then by name; undated last."""
    old = datetime(2026, 1, 1, tzinfo=timezone.utc)
    new = datetime(2026, 8, 1, tzinfo=timezone.utc)
    editions = [
        _edition('b-undated'),
        _edition('a-undated'),
        _edition('old-book', updated_dt=old),
        _edition('new-book', updated_dt=new),
        _edition('pinned-old', pinned=True, updated_dt=old),
        _edition('pinned-new', pinned=True, updated_dt=new),
    ]
    assert [e['edition_name'] for e in sort_editions(editions)] == [
        'pinned-new', 'pinned-old', 'new-book', 'old-book', 'a-undated', 'b-undated',
    ]


def test_sort_editions_pinned_by_name_not_recency():
    """Pinned editions keep a stable name order however recently they changed."""
    old = datetime(2026, 1, 1, tzinfo=timezone.utc)
    new = datetime(2026, 8, 1, tzinfo=timezone.utc)
    editions = [
        _edition('b-pinned', pinned=True, updated_dt=new),
        _edition('a-pinned', pinned=True, updated_dt=old),
    ]
    assert [e['edition_name'] for e in sort_editions(editions)] == ['a-pinned', 'b-pinned']


def test_sort_editions_featured_above_pinned():
    """An edition within its featured_until date sorts above pinned ones,
    even when the pinned edition changed more recently (Oktoberfest 2026)."""
    today = date(2026, 10, 6)
    editions = [
        _edition('current', pinned=True, updated_dt=datetime(2026, 10, 6, 12, 0, 11, tzinfo=timezone.utc)),
        _edition('oktoberfest-2026', updated_dt=datetime(2026, 10, 6, 12, 0, 0, tzinfo=timezone.utc),
                 featured_until=date(2026, 10, 6)),
        _edition('halloween-2026', featured_until=date(2026, 10, 27)),
        _edition('a-later-special', featured_until=date(2026, 10, 27)),
    ]
    assert [e['edition_name'] for e in sort_editions(editions, today)] == [
        'oktoberfest-2026', 'a-later-special', 'halloween-2026', 'current',
    ]

    # The day after, it falls back into the normal ordering on its own.
    assert [e['edition_name'] for e in sort_editions(editions, date(2026, 10, 7))] == [
        'a-later-special', 'halloween-2026', 'current', 'oktoberfest-2026',
    ]


def test_partition_editions():
    """Featured = pinned or recently changed; the rest go under Show all."""
    now = datetime(2026, 8, 24, tzinfo=timezone.utc)
    recent = now - timedelta(days=3)
    stale = now - timedelta(days=90)
    editions = [
        _edition('stale-pinned', pinned=True, updated_dt=stale),
        _edition('recent-book', updated_dt=recent),
        _edition('stale-book', updated_dt=stale),
        _edition('undated-book'),
    ]
    featured, more = partition_editions(editions, now=now)
    assert [e['edition_name'] for e in featured] == ['stale-pinned', 'recent-book']
    assert [e['edition_name'] for e in more] == ['stale-book', 'undated-book']


def test_partition_editions_featured_until_dublin_day():
    """featured_until is inclusive of the whole day in Dublin time, and keeps
    a stale edition in the main grid while it lasts."""
    stale = datetime(2026, 1, 1, tzinfo=timezone.utc)
    editions = [
        _edition('current', pinned=True, updated_dt=stale),
        _edition('special', updated_dt=stale, featured_until=date(2026, 7, 1)),
    ]
    # 23:30 on 1 July in Dublin (IST, UTC+1): still featured, and first.
    featured, more = partition_editions(editions, now=datetime(2026, 7, 1, 22, 30, tzinfo=timezone.utc))
    assert [e['edition_name'] for e in featured] == ['special', 'current']
    assert more == []
    # 00:30 on 2 July in Dublin, though still 1 July in UTC: back to normal.
    featured, more = partition_editions(editions, now=datetime(2026, 7, 1, 23, 30, tzinfo=timezone.utc))
    assert [e['edition_name'] for e in featured] == ['current']
    assert [e['edition_name'] for e in more] == ['special']


def test_write_redirects(tmp_path):
    """Every edition gets a /<name>/ redirect page, unlisted ones included."""
    editions = [
        {'edition_name': 'current', 'title': 'Current Songbook', 'url': 'https://example.com/current.pdf', 'visibility': 'public'},
        {'edition_name': 'secret-book', 'title': 'Secret Book', 'url': 'https://example.com/secret.pdf', 'visibility': 'unlisted'},
    ]
    count = write_redirects(editions, output_dir=str(tmp_path))
    assert count == 2
    for edition in editions:
        html = (tmp_path / edition['edition_name'] / 'index.html').read_text()
        assert f'<link rel="canonical" href="{edition["url"]}" />' in html
        assert edition['url'] in html

def test_get_latest_edition_info():
    """Test fetching and parsing latest.json from a mock GCS bucket."""
    mock_bucket = MagicMock()
    mock_blob = MagicMock()
    
    # Mock successful fetch
    latest_json_content = json.dumps({
        "pdf_filename": "songbook-current.pdf",
        "manifest_filename": "songbook-current.manifest.json"
    })
    mock_blob.download_as_text.return_value = latest_json_content
    mock_bucket.blob.return_value = mock_blob
    
    info = get_latest_edition_info(mock_bucket, 'current')
    assert info['pdf_filename'] == 'songbook-current.pdf'
    
    # Mock failed fetch (e.g., blob not found)
    mock_blob.download_as_text.side_effect = Exception("Not Found")
    info = get_latest_edition_info(mock_bucket, 'non-existent')
    assert info is None

def test_get_book_details_uses_published_cover(monkeypatch):
    """A published cover means no PDF download at all."""
    monkeypatch.setattr(build, 'BUCKET_NAME', 'bucket')
    process = MagicMock()
    monkeypatch.setattr(build, 'process_pdf_url', process)

    details = get_book_details('current', {
        'pdf_filename': 'book.pdf',
        'cover_filename': 'book.cover.png',
        'title': 'Ukulele Tuesday Songbook',
        'subject': 'Current edition',
    })

    process.assert_not_called()
    assert details == {
        'url': 'https://storage.googleapis.com/bucket/current/book.pdf',
        'title': 'Ukulele Tuesday Songbook',
        'subject': 'Current edition',
        'preview_image': 'https://storage.googleapis.com/bucket/current/book.cover.png',
        'cover_source': 'published',
    }


def test_get_book_details_falls_back_to_rendering_pdf(monkeypatch):
    """Books published before covers existed are still rendered from the PDF."""
    monkeypatch.setattr(build, 'BUCKET_NAME', 'bucket')
    process = MagicMock(return_value={'title': 'Old Book', 'subject': 'Old'})
    monkeypatch.setattr(build, 'process_pdf_url', process)

    details = get_book_details('old', {'pdf_filename': 'old.pdf'})

    process.assert_called_once_with(
        'old',
        'https://storage.googleapis.com/bucket/old/old.pdf',
        os.path.join(build.PREVIEW_DIR, 'old.png'),
    )
    assert details['title'] == 'Old Book'
    assert details['preview_image'] == 'previews/old.png'
    assert details['cover_source'] == 'rendered'


def test_get_book_details_title_defaults_to_edition_name(monkeypatch):
    monkeypatch.setattr(build, 'BUCKET_NAME', 'bucket')
    details = get_book_details('current', {
        'pdf_filename': 'book.pdf',
        'cover_filename': 'book.cover.png',
    })
    assert details['title'] == 'current'
    assert details['subject'] == ''


def test_get_buymeacoffee_subscriptions_pagination(requests_mock):
    """Test Buy Me a Coffee subscriptions API pagination."""
    # Set environment variable for this test
    os.environ['BUYMEACOFFEE_API_TOKEN'] = 'test-token'
    
    # Mock API responses for multiple pages
    base_url = 'https://developers.buymeacoffee.com/api/v1/subscriptions'
    
    # Page 1 - full page
    page1_data = {
        'data': [
            {'payer_name': 'John Doe', 'subscription_is_cancelled': None},
            {'payer_name': 'Jane Smith', 'subscription_is_cancelled': None},
            {'payer_name': 'Bob Wilson', 'subscription_is_cancelled': None},
        ],
        'last_page': 2,
        'next_page_url': f'{base_url}?page=2'
    }
    requests_mock.get(
        f'{base_url}?page=1&per_page=50&status=active',
        json=page1_data,
        status_code=200
    )
    
    # Page 2 - partial page
    page2_data = {
        'data': [
            {'payer_name': 'Alice Brown', 'subscription_is_cancelled': None},
        ],
        'last_page': 2,
        'next_page_url': None
    }
    requests_mock.get(
        f'{base_url}?page=2&per_page=50&status=active',
        json=page2_data,
        status_code=200
    )
    
    try:
        result = get_buymeacoffee_subscriptions()
        
        # Verify pagination worked
        assert len(requests_mock.request_history) == 2
        
        # Verify all names are present
        assert len(result) == 4
        assert 'John Doe' in result
        assert 'Jane Smith' in result
        assert 'Bob Wilson' in result
        assert 'Alice Brown' in result
    finally:
        # Clean up environment variable
        if 'BUYMEACOFFEE_API_TOKEN' in os.environ:
            del os.environ['BUYMEACOFFEE_API_TOKEN']

def test_get_buymeacoffee_subscriptions_no_token():
    """Test subscriptions API when no API token is provided."""
    # Ensure no token is set
    if 'BUYMEACOFFEE_API_TOKEN' in os.environ:
        del os.environ['BUYMEACOFFEE_API_TOKEN']
    
    result = get_buymeacoffee_subscriptions()
    
    # Failure returns None; the caller falls back to cache/default
    assert result is None

def test_get_buymeacoffee_subscriptions_api_error(requests_mock):
    """Test subscriptions API error handling."""
    # Set environment variable for this test
    os.environ['BUYMEACOFFEE_API_TOKEN'] = 'test-token'
    
    # Mock API to raise an exception
    base_url = 'https://developers.buymeacoffee.com/api/v1/subscriptions'
    requests_mock.get(
        f'{base_url}?page=1&per_page=50&status=active',
        exc=Exception("Network error")
    )
    
    try:
        result = get_buymeacoffee_subscriptions()
        
        # Failure returns None; the caller falls back to cache/default
        assert result is None
    finally:
        # Clean up environment variable
        if 'BUYMEACOFFEE_API_TOKEN' in os.environ:
            del os.environ['BUYMEACOFFEE_API_TOKEN']

def test_get_buymeacoffee_subscriptions_empty_names(requests_mock):
    """Test subscriptions API with empty names."""
    # Set environment variable for this test
    os.environ['BUYMEACOFFEE_API_TOKEN'] = 'test-token'
    
    # Mock API response with empty and valid names
    base_url = 'https://developers.buymeacoffee.com/api/v1/subscriptions'
    test_data = {
        'data': [
            {'payer_name': 'Valid Name', 'subscription_is_cancelled': None},
            {'payer_name': '', 'subscription_is_cancelled': None},
            {'payer_name': '   ', 'subscription_is_cancelled': None},
            {'payer_name': None, 'subscription_is_cancelled': None},  # None value
            {'subscription_is_cancelled': None},  # No payer_name field
        ],
        'next_page_url': None
    }
    requests_mock.get(
        f'{base_url}?page=1&per_page=50&status=active',
        json=test_data,
        status_code=200
    )
    
    try:
        result = get_buymeacoffee_subscriptions()
        
        # Should only include valid name
        assert len(result) == 1
        assert result[0] == 'Valid Name'
    finally:
        # Clean up environment variable
        if 'BUYMEACOFFEE_API_TOKEN' in os.environ:
            del os.environ['BUYMEACOFFEE_API_TOKEN']

def test_render_index_with_monthly_supporters(sample_files, sample_supporter_stats):
    """Test HTML template rendering with monthly supporters."""
    monthly_supporters = ['John Doe', 'Jane Smith', 'Bob Wilson']
    
    # Render template
    html = render_index(
        sample_files, 
        last_updated='2024-01-01T12:00:00Z',
        base_url='https://test.example.com',
        supporter_stats=sample_supporter_stats,
        monthly_supporters=monthly_supporters
    )
    
    # Check that monthly supporters section is present
    assert 'Special thanks to our monthly supporters:' in html
    assert 'John Doe' in html
    assert 'Jane Smith' in html
    assert 'Bob Wilson' in html

def test_get_edition_changes():
    """Test fetching and parsing an edition's changes.json."""
    mock_bucket = MagicMock()
    mock_bucket.name = 'test-bucket'
    mock_blob = MagicMock()

    changes_content = json.dumps({
        'edition': 'current',
        'entries': [
            {'generated_at': '2026-06-09T10:48:10+00:00', 'added': ['A - B'], 'removed': []},
        ],
    })
    mock_blob.download_as_text.return_value = changes_content
    mock_bucket.blob.return_value = mock_blob

    changes = get_edition_changes(mock_bucket, 'current')
    assert changes['edition'] == 'current'
    assert len(changes['entries']) == 1

    # Verify it fetches the expected blob path.
    mock_bucket.blob.assert_called_with('current/changes.json')

    # Mock failed fetch (e.g., blob not found)
    mock_blob.download_as_text.side_effect = Exception("Not Found")
    assert get_edition_changes(mock_bucket, 'current') is None


def test_format_changelog_date():
    """Test formatting an ISO timestamp into a short date."""
    assert format_changelog_date('2026-06-09T10:48:10.406245+00:00') == '9 Jun 2026'
    assert format_changelog_date('2026-12-25T00:00:00Z') == '25 Dec 2026'
    # Missing or unparseable timestamps fall back to an empty string.
    assert format_changelog_date(None) == ''
    assert format_changelog_date('') == ''
    assert format_changelog_date('not-a-date') == ''


def test_song_sheet_url():
    """Test deriving a song's chord-sheet URL from its "Title - Artist" string."""
    sheets = 'https://ukuleletuesday.github.io/songs/sheets'
    # Apostrophes are dropped (not hyphenated) and other punctuation collapses
    # to single hyphens, matching the songs site's slug convention.
    assert song_sheet_url("Can't Get You Out of My Head - Kylie Minogue") == \
        f'{sheets}/cant-get-you-out-of-my-head-kylie-minogue/'
    # Accents are stripped to their ASCII base.
    assert song_sheet_url('Crème Brûlée - Béyoncé') == f'{sheets}/creme-brulee-beyonce/'
    # Curly apostrophes are dropped just like straight ones.
    assert song_sheet_url('Don’t Stop - Fleetwood Mac') == f'{sheets}/dont-stop-fleetwood-mac/'
    # A name with no slug-able characters yields None so callers skip linking.
    assert song_sheet_url('!!!') is None
    assert song_sheet_url('') is None


def test_build_changelog():
    """Test building the 'What's new' panel data from changes.json."""
    changes = {
        'edition': 'current',
        'entries': [
            {
                'generated_at': '2026-06-09T10:48:10+00:00',
                'added': ['New Song - Artist A', 'Another One - Artist B'],
                'removed': ['Old Song - Artist C'],
                'added_count': 2,
                'removed_count': 1,
            },
            {
                'generated_at': '2026-06-02T15:23:23+00:00',
                'added': ['Hey Jude - The Beatles'],
                'removed': [],
                'added_count': 1,
                'removed_count': 0,
            },
        ],
    }
    result = build_changelog(changes)

    sheets = 'https://ukuleletuesday.github.io/songs/sheets'

    # Latest change is shown in full, with a formatted date. Each song carries
    # its display name and a link to its chord sheet.
    assert result['latest'] == {
        'date': '9 Jun 2026',
        'added': [
            {'name': 'New Song - Artist A', 'url': f'{sheets}/new-song-artist-a/'},
            {'name': 'Another One - Artist B', 'url': f'{sheets}/another-one-artist-b/'},
        ],
        'removed': [
            {'name': 'Old Song - Artist C', 'url': f'{sheets}/old-song-artist-c/'},
        ],
    }

    # Earlier changes carry the same full shape (date + song lists) as the latest.
    assert result['earlier'] == [
        {
            'date': '2 Jun 2026',
            'added': [
                {'name': 'Hey Jude - The Beatles', 'url': f'{sheets}/hey-jude-the-beatles/'},
            ],
            'removed': [],
        },
    ]

    # No changes -> None
    assert build_changelog(None) is None
    assert build_changelog({'edition': 'current', 'entries': []}) is None
    # Entries with no additions or removals are ignored.
    assert build_changelog({'entries': [{'added': [], 'removed': []}]}) is None


def test_build_changelog_history_limit():
    """The earlier-changes list is capped at the history limit."""
    entries = [
        {
            'generated_at': f'2026-06-{day:02d}T00:00:00+00:00',
            'added': [f'Song {day}'],
            'removed': [],
            'added_count': 1,
            'removed_count': 0,
        }
        for day in range(20, 0, -1)  # 20 entries, newest-first
    ]
    result = build_changelog({'entries': entries}, history_limit=10)
    # 1 latest + 10 earlier shown out of 20 total.
    assert len(result['earlier']) == 10


def test_render_index_with_changelog(sample_supporter_stats):
    """Test that a songbook's changelog renders a 'What's new' panel."""
    files = [{
        'title': 'Current Songbook',
        'subject': 'Weekly',
        'url': 'https://example.com/current.pdf',
        'preview_image': 'previews/current.png',
        'filename': 'current.pdf',
        'changelog': {
            'latest': {
                'date': '9 Jun 2026',
                'added': [{'name': 'Brand New Song - The Band',
                           'url': 'https://ukuleletuesday.github.io/songs/sheets/brand-new-song-the-band/'}],
                'removed': [{'name': 'Retired Song - Old Act',
                             'url': 'https://ukuleletuesday.github.io/songs/sheets/retired-song-old-act/'}],
            },
            'earlier': [
                {
                    'date': '2 Jun 2026',
                    'added': [{'name': 'An Older Addition - Some Artist',
                               'url': 'https://ukuleletuesday.github.io/songs/sheets/an-older-addition-some-artist/'}],
                    'removed': [],
                },
            ],
        },
    }]

    hidden_html = render_index(files, supporter_stats=sample_supporter_stats)
    assert "What's new" not in hidden_html
    assert 'Brand New Song - The Band' not in hidden_html

    html = render_index(files, supporter_stats=sample_supporter_stats, show_changelog=True)

    assert "What's new" in html
    # The top summary no longer shows the (x added, x removed) counts.
    assert "What's new (" not in html
    assert 'Added' in html
    assert 'Removed' in html
    assert 'Brand New Song - The Band' in html
    assert 'Retired Song - Old Act' in html
    # Songs link to their chord sheets on the songs site.
    assert 'https://ukuleletuesday.github.io/songs/sheets/brand-new-song-the-band/' in html
    assert '9 Jun 2026' in html
    # Earlier changes are revealed via a button and list their songs in full.
    assert 'changelog-more' in html
    assert 'Earlier changes' in html
    assert '2 Jun 2026' in html
    assert 'An Older Addition - Some Artist' in html


def test_render_index_without_changelog(sample_files, sample_supporter_stats):
    """Test that songbooks without a changelog show no 'What's new' panel."""
    html = render_index(sample_files, supporter_stats=sample_supporter_stats)
    assert "What's new" not in html


def test_render_index_without_monthly_supporters(sample_files, sample_supporter_stats):
    """Test HTML template rendering without monthly supporters."""
    # Render template with empty list
    html = render_index(
        sample_files, 
        last_updated='2024-01-01T12:00:00Z',
        base_url='https://test.example.com',
        supporter_stats=sample_supporter_stats,
        monthly_supporters=[]
    )
    
    # Monthly supporters section should not be present
    assert 'Special thanks to our monthly supporters:' not in html


def test_verbose_output_get_latest_edition_info(capsys):
    """Test that get_latest_edition_info prints verbose output."""
    mock_bucket = MagicMock()
    mock_bucket.name = 'test-bucket'
    mock_blob = MagicMock()
    
    latest_json_content = json.dumps({
        "pdf_filename": "songbook-current.pdf",
        "manifest_filename": "songbook-current.manifest.json"
    })
    mock_blob.download_as_text.return_value = latest_json_content
    mock_bucket.blob.return_value = mock_blob
    
    get_latest_edition_info(mock_bucket, 'current')
    
    captured = capsys.readouterr()
    assert 'Fetching latest.json from:' in captured.out
    assert 'https://storage.googleapis.com/test-bucket/current/latest.json' in captured.out


def test_create_session_with_retry():
    """Test that create_session_with_retry creates a properly configured session."""
    session = create_session_with_retry(max_retries=3, backoff_factor=2)
    
    # Verify session has the right adapters
    assert "https://" in session.adapters
    assert "http://" in session.adapters
    
    # Verify the adapter is HTTPAdapter with retry config
    adapter = session.adapters["https://"]
    assert adapter.max_retries.total == 3
    assert adapter.max_retries.backoff_factor == 2
    assert 429 not in adapter.max_retries.status_forcelist  # we bail on 429, not retry it
    assert adapter.max_retries.respect_retry_after_header is False
    assert 'GET' in adapter.max_retries.allowed_methods
    assert adapter.max_retries.raise_on_status is False


def test_get_buymeacoffee_stats_success(requests_mock):
    """Test successful API call for stats."""
    os.environ['BUYMEACOFFEE_API_TOKEN'] = 'test-token'
    
    base_url = 'https://developers.buymeacoffee.com/api/v1/supporters'
    
    successful_data = {
        'data': [
            {'support_coffees': '5', 'support_coffee_price': '3'},
        ],
        'next_page_url': None
    }
    
    requests_mock.get(base_url, json=successful_data, status_code=200)
    
    try:
        result = get_buymeacoffee_stats()
        
        # Should succeed on first try
        assert result['total_amount'] == 15  # 5 * 3
        assert result['supporter_count'] == 1
        # Must request JSON so auth failures come back as a clean 401, not a login redirect
        assert requests_mock.last_request.headers.get('Accept') == 'application/json'
    finally:
        if 'BUYMEACOFFEE_API_TOKEN' in os.environ:
            del os.environ['BUYMEACOFFEE_API_TOKEN']


def test_get_buymeacoffee_stats_fallback_on_error(requests_mock, capsys):
    """Test that get_buymeacoffee_stats returns fallback and logs the error body."""
    os.environ['BUYMEACOFFEE_API_TOKEN'] = 'test-token'

    base_url = 'https://developers.buymeacoffee.com/api/v1/supporters'

    # Mock: API returns a 502 with a diagnostic body (mirrors issue #32)
    requests_mock.get(base_url, status_code=502, text='Bad Gateway: upstream timed out')

    try:
        result = get_buymeacoffee_stats()

        # Failure returns None; the caller falls back to cache/default
        assert result is None
        # The response body must be surfaced in logs for diagnosis
        captured = capsys.readouterr()
        assert 'status 502' in captured.out
        assert 'Bad Gateway: upstream timed out' in captured.out
    finally:
        if 'BUYMEACOFFEE_API_TOKEN' in os.environ:
            del os.environ['BUYMEACOFFEE_API_TOKEN']


def test_get_buymeacoffee_stats_401_flags_token(requests_mock, capsys):
    """A 401 (expired/revoked token) should fall back and flag the token, not a phantom 502."""
    os.environ['BUYMEACOFFEE_API_TOKEN'] = 'test-token'

    base_url = 'https://developers.buymeacoffee.com/api/v1/supporters'

    # Mirrors the real failure: with Accept: application/json the API returns a clean 401
    requests_mock.get(base_url, status_code=401, json={'error': 'Unauthenticated.'})

    try:
        result = get_buymeacoffee_stats()

        # Returns None; the log points at the token rather than a misleading gateway error
        assert result is None
        captured = capsys.readouterr()
        assert 'status 401' in captured.out
        assert 'Unauthenticated' in captured.out
        assert 'regenerate BUYMEACOFFEE_API_TOKEN' in captured.out
    finally:
        if 'BUYMEACOFFEE_API_TOKEN' in os.environ:
            del os.environ['BUYMEACOFFEE_API_TOKEN']


def test_get_buymeacoffee_stats_429_bails_with_retry_after(requests_mock, capsys):
    """A 429 bails to fallback immediately and logs the (unhonored) Retry-After."""
    os.environ['BUYMEACOFFEE_API_TOKEN'] = 'test-token'

    base_url = 'https://developers.buymeacoffee.com/api/v1/supporters'
    requests_mock.get(base_url, status_code=429, headers={'Retry-After': '3600'}, json={'error': 'Too Many Requests'})

    try:
        result = get_buymeacoffee_stats()

        assert result is None  # bailed, no waiting
        out = capsys.readouterr().out
        assert 'status 429' in out
        assert 'Retry-After=3600' in out
        assert 'bailing to fallback' in out
    finally:
        if 'BUYMEACOFFEE_API_TOKEN' in os.environ:
            del os.environ['BUYMEACOFFEE_API_TOKEN']


def test_get_buymeacoffee_stats_timeout_logs_page(requests_mock, capsys):
    """A request timeout falls back and logs which page timed out."""
    import requests
    os.environ['BUYMEACOFFEE_API_TOKEN'] = 'test-token'

    base_url = 'https://developers.buymeacoffee.com/api/v1/supporters'
    requests_mock.get(base_url, exc=requests.exceptions.Timeout)

    try:
        result = get_buymeacoffee_stats()

        assert result is None  # failed fetch
        captured = capsys.readouterr()
        assert 'timed out after 10s on page 1' in captured.out
    finally:
        if 'BUYMEACOFFEE_API_TOKEN' in os.environ:
            del os.environ['BUYMEACOFFEE_API_TOKEN']


def test_get_buymeacoffee_stats_logs_progress(requests_mock, capsys):
    """A successful fetch logs per-page progress (with running totals) and elapsed time."""
    os.environ['BUYMEACOFFEE_API_TOKEN'] = 'test-token'

    base_url = 'https://developers.buymeacoffee.com/api/v1/supporters'
    requests_mock.get(
        base_url,
        json={'data': [{'support_coffees': '3', 'support_coffee_price': '3'}], 'next_page_url': None},
        status_code=200,
    )

    try:
        get_buymeacoffee_stats()

        out = capsys.readouterr().out
        assert 'Requesting supporters page 1' in out   # progress, printed before the request
        assert 'running total 1' in out                # per-page running total
        assert 'page(s) in' in out                     # elapsed-time summary
    finally:
        if 'BUYMEACOFFEE_API_TOKEN' in os.environ:
            del os.environ['BUYMEACOFFEE_API_TOKEN']


def test_get_buymeacoffee_subscriptions_success(requests_mock):
    """Test successful API call for subscriptions."""
    os.environ['BUYMEACOFFEE_API_TOKEN'] = 'test-token'
    
    base_url = 'https://developers.buymeacoffee.com/api/v1/subscriptions'
    
    successful_data = {
        'data': [
            {'payer_name': 'John Doe', 'subscription_is_cancelled': None},
        ],
        'next_page_url': None
    }
    
    requests_mock.get(base_url, json=successful_data, status_code=200)
    
    try:
        result = get_buymeacoffee_subscriptions()
        
        # Should succeed
        assert len(result) == 1
        assert 'John Doe' in result
    finally:
        if 'BUYMEACOFFEE_API_TOKEN' in os.environ:
            del os.environ['BUYMEACOFFEE_API_TOKEN']


def test_get_buymeacoffee_subscriptions_empty_on_error(requests_mock, capsys):
    """Test that get_buymeacoffee_subscriptions returns empty and logs the error body."""
    os.environ['BUYMEACOFFEE_API_TOKEN'] = 'test-token'

    base_url = 'https://developers.buymeacoffee.com/api/v1/subscriptions'

    # Mock: API returns a 502 with a diagnostic body (mirrors issue #32)
    requests_mock.get(base_url, status_code=502, text='Bad Gateway: upstream timed out')

    try:
        result = get_buymeacoffee_subscriptions()

        # Failure returns None; the caller falls back to cache/default
        assert result is None
        # The response body must be surfaced in logs for diagnosis
        captured = capsys.readouterr()
        assert 'status 502' in captured.out
        assert 'Bad Gateway: upstream timed out' in captured.out
    finally:
        if 'BUYMEACOFFEE_API_TOKEN' in os.environ:
            del os.environ['BUYMEACOFFEE_API_TOKEN']


def test_logging_retry_announces_retry_after(capsys, monkeypatch):
    """The retry logs each wait, so a rate-limited request isn't a silent gap."""
    import time
    from unittest.mock import MagicMock
    from build import _LoggingRetry

    # Don't actually sleep through the Retry-After during the test.
    monkeypatch.setattr(time, 'sleep', lambda *a, **k: None)

    retry = _LoggingRetry(total=5, status_forcelist=[429], respect_retry_after_header=True)
    response = MagicMock(status=429, headers={'Retry-After': '5'})
    retry.sleep(response)

    out = capsys.readouterr().out
    assert 'status 429' in out
    assert 'Retry-After' in out
    assert 'sleeping 5s' in out


def test_fetch_with_cache_uses_fresh_cache(tmp_path, monkeypatch):
    """A fresh cache is used and the fetcher is not called."""
    import build
    monkeypatch.setattr(build, 'CACHE_DIR', str(tmp_path))
    build._write_cache('stats', {'total_amount': 500, 'supporter_count': 25, 'currency': '€'})

    called = []
    def fetch():
        called.append(True)
        return {'total_amount': 999, 'supporter_count': 99, 'currency': '€'}

    result = build._fetch_with_cache('stats', fetch, build.DEFAULT_STATS, 'supporter stats')
    assert result == {'total_amount': 500, 'supporter_count': 25, 'currency': '€'}
    assert called == []  # fetcher skipped


def test_fetch_with_cache_refetches_when_stale(tmp_path, monkeypatch):
    """A missing cache triggers a fresh fetch, which is then persisted."""
    import build
    monkeypatch.setattr(build, 'CACHE_DIR', str(tmp_path))

    fresh = {'total_amount': 999, 'supporter_count': 99, 'currency': '€'}
    result = build._fetch_with_cache('stats', lambda: fresh, build.DEFAULT_STATS, 'supporter stats')

    assert result == fresh
    assert build._read_cache('stats')['data'] == fresh


def test_fetch_with_cache_reuses_stale_on_failure(tmp_path, monkeypatch):
    """When the fetch fails (None) but a cache exists, reuse the cached value."""
    import build
    monkeypatch.setattr(build, 'CACHE_DIR', str(tmp_path))
    build._write_cache('subscriptions', ['Alice', 'Bob'])
    # Force the entry to look stale so a fetch is attempted.
    monkeypatch.setattr(build, '_cache_age', lambda entry: build.timedelta(days=999))

    result = build._fetch_with_cache('subscriptions', lambda: None, build.DEFAULT_SUBSCRIPTIONS, 'monthly supporters')
    assert result == ['Alice', 'Bob']


def test_fetch_with_cache_falls_back_to_default(tmp_path, monkeypatch):
    """No cache plus a failed fetch falls back to the built-in default."""
    import build
    monkeypatch.setattr(build, 'CACHE_DIR', str(tmp_path))

    result = build._fetch_with_cache('stats', lambda: None, build.DEFAULT_STATS, 'supporter stats')
    assert result == build.DEFAULT_STATS


if __name__ == '__main__':
    pytest.main([__file__, '-v'])


def test_build_feed():
    """The feed carries both sections in order, absolute URLs, and every
    edition (unlisted included) in redirects."""
    featured = [{
        'edition_name': 'current', 'title': 'Ukulele Tuesday - Current Songbook',
        'subject': 'The current edition.\n', 'url': 'https://example.com/current.pdf',
        'filename': 'current.pdf', 'preview_image': 'https://example.com/current.cover.png',
        'updated_at': '2026-11-29T21:58:06+00:00', 'recently_updated': True, 'pinned': True,
        'visibility': 'public',
    }]
    more = [{
        'edition_name': 'old', 'title': 'Old Book', 'url': 'https://example.com/old.pdf',
        'preview_image': 'previews/old.png', 'updated_at': None, 'visibility': 'public',
    }]
    unlisted = {'edition_name': 'secret', 'title': 'Secret', 'url': 'https://example.com/secret.pdf',
                'visibility': 'unlisted'}
    feed = build_feed(featured, more, featured + more + [unlisted],
                      last_updated='2026-11-29T21:58:06+00:00',
                      supporter_stats={'total_amount': 1, 'supporter_count': 1, 'currency': '€'},
                      monthly_supporters=['Ann'], base_url='https://songbooks.example',
                      now=datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert feed['version'] == 1
    assert feed['generated_at'] == '2026-12-01T00:00:00+00:00'
    assert [e['edition'] for e in feed['featured']] == ['current']
    assert [e['edition'] for e in feed['more']] == ['old']
    current = feed['featured'][0]
    assert current['title'] == 'Current Songbook'
    assert current['subject'] == 'The current edition.'
    assert current['pinned'] and current['recently_updated']
    # A cover rendered locally is made absolute against the site's URL
    assert feed['more'][0]['cover_url'] == 'https://songbooks.example/previews/old.png'
    assert feed['redirects'] == {
        'current': 'https://example.com/current.pdf',
        'old': 'https://example.com/old.pdf',
        'secret': 'https://example.com/secret.pdf',
    }
    assert feed['monthly_supporters'] == ['Ann']


def test_write_feed(tmp_path):
    write_feed({'version': 1, 'featured': [], 'more': []}, output_dir=str(tmp_path))
    assert json.loads((tmp_path / 'songbooks.json').read_text()) == {'version': 1, 'featured': [], 'more': []}
