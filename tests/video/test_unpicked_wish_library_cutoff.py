"""a wish with no profile of its own comes off at its library's default
cutoff when a download lands: the profile the drain searches it under (its
library's default, a copy by its own library, then new movies / shows use,
then Default), not its kind's default alone."""

from __future__ import annotations

import pytest

import core.video.libraries as libs
import core.video.quality_profile as qp
from core.automation.handlers import video_process_wishlist as vpw
from core.video import download_monitor as dm
from database.video_database import VideoDatabase


@pytest.fixture()
def installed(tmp_path, monkeypatch):
    import api.video as videoapi
    monkeypatch.setattr(libs, "title_tags", lambda db, kind, tmdb_id: {"genres": [], "keywords": []})
    monkeypatch.setattr(vpw, "_backfill_movie_available_dates", lambda *a, **k: None)
    vdb = VideoDatabase(database_path=str(tmp_path / "video_library.db"))
    vdb.set_setting("movies_path", "/media/movies")
    vdb.set_setting("tv_path", "/media/tv")
    videoapi._video_db = vdb
    try:
        yield vdb
    finally:
        videoapi._video_db = None


def _library_default(db, kind, cut, *, default_cut, library=None):
    """Default's cutoff, and a named profile as a library's default (the main one)."""
    qp.save(db, dict(qp.load(db), cutoff_resolution=default_cut))
    named = qp.save_named(db, None, "Library %s" % cut, {"cutoff_resolution": cut})
    lib = library or next(x for x in libs.list_libraries(db, kind) if x["builtin"] == "main")
    libs.update_library(db, lib["id"], {"options": {"quality_profile_id": named["id"]}})
    return named["id"]


def _movie_wish(db, tmdb=7, **kw):
    db.add_movie_to_wishlist(tmdb, "Movie %s" % tmdb, year="2020", status="wanted", **kw)


def _episode_wish(db, tmdb=9):
    db.add_episodes_to_wishlist(tmdb, "Show %s" % tmdb,
                                [{"season_number": 1, "episode_number": 1, "air_date": "2020-01-01"}])


def test_an_unpicked_movie_at_its_library_cutoff_comes_off(installed):
    _library_default(installed, "movie", "1080p", default_cut="2160p")
    _movie_wish(installed)
    dm._remove_satisfied_movie_wishes(installed, 7, "1080p", False)
    assert not installed.wishlist_has("movie", tmdb_id=7)


def test_an_unpicked_movie_below_its_library_cutoff_stays(installed):
    _library_default(installed, "movie", "2160p", default_cut="720p")
    _movie_wish(installed)
    dm._remove_satisfied_movie_wishes(installed, 7, "1080p", False)
    assert installed.wishlist_has("movie", tmdb_id=7)


def test_an_unpicked_episode_at_its_library_cutoff_comes_off(installed):
    _library_default(installed, "show", "1080p", default_cut="2160p")
    _episode_wish(installed)
    dm._remove_satisfied_episode_wishes(installed, 9, 1, 1, "1080p", False)
    assert not installed.wishlist_has_episode(9, 1, 1)


def test_a_copy_is_judged_by_its_own_librarys_default(installed):
    docs = libs.create_library(installed, {"kind": "movie", "name": "Docs", "path": "/media/docs"})
    _library_default(installed, "movie", "720p", default_cut="2160p", library=docs)
    _movie_wish(installed, video_library_id=docs["id"])
    _movie_wish(installed)                                   # the title's own row, judged by Default
    dm._remove_satisfied_movie_wishes(installed, 7, "720p", False, scope={"video_library_id": docs["id"]})
    assert installed.get_movie_wishlist_profiles(7, video_library_id=docs["id"]) == []
    dm._remove_satisfied_movie_wishes(installed, 7, "720p", False, scope={"video_library_id": None})
    assert installed.get_movie_wishlist_profiles(7, video_library_id=None) != []


def test_a_wish_with_a_profile_of_its_own_is_still_judged_by_it(installed):
    _library_default(installed, "movie", "1080p", default_cut="720p")
    own = qp.save_named(installed, None, "Own", {"cutoff_resolution": "2160p"})
    _movie_wish(installed, quality_profile_id=own["id"])
    dm._remove_satisfied_movie_wishes(installed, 7, "1080p", False)
    assert installed.wishlist_has("movie", tmdb_id=7)


def test_a_movie_landing_at_its_library_cutoff_takes_the_wish_off(installed):
    pid = _library_default(installed, "movie", "1080p", default_cut="2160p")
    _movie_wish(installed)
    # the grab records the library's default, as build_download_record does
    dm._wishlist_obtained(installed, {"id": 1, "kind": "movie", "title": "Movie 7", "media_id": "7",
                                      "media_source": "tmdb", "quality_profile_id": pid},
                          {"quality_label": "WEBDL-1080p"})
    assert not installed.wishlist_has("movie", tmdb_id=7)


def test_an_episode_landing_at_its_library_cutoff_takes_the_wish_off(installed):
    pid = _library_default(installed, "show", "1080p", default_cut="2160p")
    _episode_wish(installed)
    dm._wishlist_obtained(installed, {"id": 2, "kind": "show", "title": "Show 9", "media_id": "9",
                                      "media_source": "tmdb", "quality_profile_id": pid,
                                      "search_ctx": '{"season": 1, "episode": 1}'},
                          {"quality_label": "WEBDL-1080p"})
    assert not installed.wishlist_has_episode(9, 1, 1)
