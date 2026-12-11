use serde::{Deserialize, Serialize};
use base64::Engine;
use windows::Media::Control::{
    GlobalSystemMediaTransportControlsSession,
    GlobalSystemMediaTransportControlsSessionManager,
    GlobalSystemMediaTransportControlsSessionPlaybackStatus,
};
use windows::Storage::Streams::DataReader;

#[derive(Serialize, Deserialize, Debug, Clone)]
#[serde(rename_all = "camelCase")]
pub struct MediaTrackInfo {
    pub title: String,
    pub artist: String,
    pub album: String,
    pub album_art_url: Option<String>,
    pub is_playing: bool,
    pub position: u64,
    pub duration: u64,
    pub app_name: String,
    pub has_session: bool,
}

impl Default for MediaTrackInfo {
    fn default() -> Self {
        Self {
            title: "Spotify".to_string(),
            artist: "Tidak ada lagu diputar".to_string(),
            album: "".to_string(),
            album_art_url: None,
            is_playing: false,
            position: 0,
            duration: 0,
            app_name: "Spotify".to_string(),
            has_session: false,
        }
    }
}

/// Cari session media aktif, memprioritaskan yang sedang memutar (Playing)
fn get_target_session(
    manager: &GlobalSystemMediaTransportControlsSessionManager,
) -> Option<GlobalSystemMediaTransportControlsSession> {
    if let Ok(sessions) = manager.GetSessions() {
        let mut spotify_playing: Option<GlobalSystemMediaTransportControlsSession> = None;
        let mut any_playing: Option<GlobalSystemMediaTransportControlsSession> = None;
        let mut spotify_session: Option<GlobalSystemMediaTransportControlsSession> = None;
        let mut any_paused: Option<GlobalSystemMediaTransportControlsSession> = None;

        for session in sessions {
            let app_id = session.SourceAppUserModelId().unwrap_or_default().to_string();
            let is_spotify = app_id.to_lowercase().contains("spotify");

            if let Ok(playback) = session.GetPlaybackInfo() {
                if let Ok(status) = playback.PlaybackStatus() {
                    if status == GlobalSystemMediaTransportControlsSessionPlaybackStatus::Playing {
                        if is_spotify {
                            spotify_playing = Some(session.clone());
                        } else if any_playing.is_none() {
                            any_playing = Some(session.clone());
                        }
                    } else if status == GlobalSystemMediaTransportControlsSessionPlaybackStatus::Paused {
                        if is_spotify && spotify_session.is_none() {
                            spotify_session = Some(session.clone());
                        } else if any_paused.is_none() {
                            any_paused = Some(session.clone());
                        }
                    }
                }
            }

            if is_spotify && spotify_session.is_none() {
                spotify_session = Some(session.clone());
            }
        }

        // Prioritas pencarian:
        // 1. Spotify yang sedang memutar musik
        if let Some(s) = spotify_playing {
            return Some(s);
        }
        // 2. Aplikasi lain yang sedang aktif memutar (YouTube / Edge / Chrome / VLC)
        if let Some(s) = any_playing {
            return Some(s);
        }
        // 3. CurrentSession aktif Windows
        if let Ok(cur) = manager.GetCurrentSession() {
            return Some(cur);
        }
        // 4. Spotify yang sedang dijeda (paused)
        if let Some(s) = spotify_session {
            return Some(s);
        }
        // 5. Aplikasi lain yang sedang dijeda (paused)
        if let Some(s) = any_paused {
            return Some(s);
        }
    }

    manager.GetCurrentSession().ok()
}

#[cfg(target_os = "windows")]
fn send_media_key(vk: u8) {
    unsafe {
        windows::Win32::UI::Input::KeyboardAndMouse::keybd_event(
            vk,
            0,
            windows::Win32::UI::Input::KeyboardAndMouse::KEYBD_EVENT_FLAGS(0),
            0,
        );
        windows::Win32::UI::Input::KeyboardAndMouse::keybd_event(
            vk,
            0,
            windows::Win32::UI::Input::KeyboardAndMouse::KEYEVENTF_KEYUP,
            0,
        );
    }
}

#[cfg(not(target_os = "windows"))]
fn send_media_key(_vk: u8) {}

/// Ekstrak thumbnail/album art dari session
fn extract_thumbnail(
    properties: &windows::Media::Control::GlobalSystemMediaTransportControlsSessionMediaProperties,
) -> Option<String> {
    let thumb_ref = properties.Thumbnail().ok()?;
    let stream = thumb_ref.OpenReadAsync().ok()?.get().ok()?;
    let size = stream.Size().ok()? as usize;

    if size == 0 || size > 15_000_000 {
        return None;
    }

    let content_type = stream.ContentType().unwrap_or_default().to_string();
    let mime = if content_type.is_empty() {
        "image/jpeg".to_string()
    } else {
        content_type
    };

    let reader = DataReader::CreateDataReader(&stream).ok()?;
    let _ = reader.LoadAsync(size as u32).ok()?.get();

    let mut bytes = vec![0u8; size];
    reader.ReadBytes(&mut bytes).ok()?;

    let encoded = base64::engine::general_purpose::STANDARD.encode(&bytes);
    Some(format!("data:{};base64,{}", mime, encoded))
}

/// Ambil status media saat ini (Spotify / Windows Media)
pub fn fetch_current_media() -> MediaTrackInfo {
    unsafe {
        let _ = windows::Win32::System::Com::CoInitializeEx(
            None,
            windows::Win32::System::Com::COINIT_MULTITHREADED,
        );
    }
    let manager = match GlobalSystemMediaTransportControlsSessionManager::RequestAsync() {
        Ok(op) => match op.get() {
            Ok(m) => m,
            Err(_) => return MediaTrackInfo::default(),
        },
        Err(_) => return MediaTrackInfo::default(),
    };

    let session = match get_target_session(&manager) {
        Some(s) => s,
        None => return MediaTrackInfo::default(),
    };

    let app_id = session.SourceAppUserModelId().unwrap_or_default().to_string();
    let app_name = if app_id.to_lowercase().contains("spotify") {
        "Spotify".to_string()
    } else if !app_id.is_empty() {
        app_id
            .split('\\')
            .last()
            .unwrap_or("Media")
            .trim_end_matches(".exe")
            .to_string()
    } else {
        "Spotify".to_string()
    };

    // Properties (Title, Artist, Album, Thumbnail)
    let (title, artist, album, album_art_url) = if let Ok(prop_op) = session.TryGetMediaPropertiesAsync() {
        if let Ok(prop) = prop_op.get() {
            let t = prop.Title().unwrap_or_default().to_string();
            let a = prop.Artist().unwrap_or_default().to_string();
            let alb = prop.AlbumTitle().unwrap_or_default().to_string();
            let thumb = extract_thumbnail(&prop);
            (t, a, alb, thumb)
        } else {
            (String::new(), String::new(), String::new(), None)
        }
    } else {
        (String::new(), String::new(), String::new(), None)
    };

    // Playback status
    let is_playing = if let Ok(info) = session.GetPlaybackInfo() {
        if let Ok(status) = info.PlaybackStatus() {
            status == GlobalSystemMediaTransportControlsSessionPlaybackStatus::Playing
        } else {
            false
        }
    } else {
        false
    };

    // Timeline properties (position & duration)
    let (position, duration) = if let Ok(timeline) = session.GetTimelineProperties() {
        let dur_raw = timeline.EndTime().unwrap_or_default().Duration;
        let dur = (dur_raw.max(0) / 10_000_000) as u64;

        let base_pos_100ns = timeline.Position().unwrap_or_default().Duration;

        let calculated_pos_100ns = if is_playing {
            if let Ok(last_updated) = timeline.LastUpdatedTime() {
                let last_utc_ticks = last_updated.UniversalTime;
                if last_utc_ticks > 0 {
                    let now_since_unix = std::time::SystemTime::now()
                        .duration_since(std::time::UNIX_EPOCH)
                        .unwrap_or_default();
                    // 11,644,473,600 detik antara 1601-01-01 dan 1970-01-01 (Windows FILETIME epoch)
                    let now_filetime_100ns = (now_since_unix.as_secs() + 11_644_473_600) as i64 * 10_000_000
                        + (now_since_unix.subsec_nanos() as i64 / 100);

                    let elapsed_100ns = now_filetime_100ns.saturating_sub(last_utc_ticks);
                    if elapsed_100ns >= 0 && elapsed_100ns < 86_400 * 10_000_000 {
                        base_pos_100ns + elapsed_100ns
                    } else {
                        base_pos_100ns
                    }
                } else {
                    base_pos_100ns
                }
            } else {
                base_pos_100ns
            }
        } else {
            base_pos_100ns
        };

        let pos = (calculated_pos_100ns.max(0) / 10_000_000) as u64;
        let pos = if dur > 0 { pos.min(dur) } else { pos };
        (pos, dur)
    } else {
        (0, 0)
    };

    let clean_title = if title.trim().is_empty() {
        "Spotify".to_string()
    } else {
        title
    };

    let clean_artist = if artist.trim().is_empty() {
        "Tidak ada artis".to_string()
    } else {
        artist
    };

    MediaTrackInfo {
        title: clean_title,
        artist: clean_artist,
        album,
        album_art_url,
        is_playing,
        position,
        duration,
        app_name,
        has_session: true,
    }
}

/// Toggle Play / Pause pada session aktif
pub fn toggle_play_pause() -> bool {
    unsafe {
        let _ = windows::Win32::System::Com::CoInitializeEx(
            None,
            windows::Win32::System::Com::COINIT_MULTITHREADED,
        );
    }
    let manager = match GlobalSystemMediaTransportControlsSessionManager::RequestAsync() {
        Ok(op) => match op.get() {
            Ok(m) => m,
            Err(_) => {
                send_media_key(0xB3); // VK_MEDIA_PLAY_PAUSE
                return true;
            }
        },
        Err(_) => {
            send_media_key(0xB3);
            return true;
        }
    };

    if let Some(session) = get_target_session(&manager) {
        if let Ok(op) = session.TryTogglePlayPauseAsync() {
            if let Ok(res) = op.get() {
                if res {
                    return true;
                }
            }
        }
    }
    send_media_key(0xB3);
    true
}

/// Skip ke lagu berikutnya
pub fn next_track() -> bool {
    unsafe {
        let _ = windows::Win32::System::Com::CoInitializeEx(
            None,
            windows::Win32::System::Com::COINIT_MULTITHREADED,
        );
    }
    let manager = match GlobalSystemMediaTransportControlsSessionManager::RequestAsync() {
        Ok(op) => match op.get() {
            Ok(m) => m,
            Err(_) => {
                send_media_key(0xB0); // VK_MEDIA_NEXT_TRACK
                return true;
            }
        },
        Err(_) => {
            send_media_key(0xB0);
            return true;
        }
    };

    if let Some(session) = get_target_session(&manager) {
        let is_next_enabled = session
            .GetPlaybackInfo()
            .ok()
            .and_then(|p| p.Controls().ok())
            .and_then(|c| c.IsNextEnabled().ok())
            .unwrap_or(false);

        if is_next_enabled {
            if let Ok(op) = session.TrySkipNextAsync() {
                if let Ok(res) = op.get() {
                    if res {
                        return true;
                    }
                }
            }
        }
    }
    // Fallback hardware multimedia key
    send_media_key(0xB0);
    true
}

/// Kembali ke lagu sebelumnya / Undo ke detik 0
pub fn previous_track() -> bool {
    unsafe {
        let _ = windows::Win32::System::Com::CoInitializeEx(
            None,
            windows::Win32::System::Com::COINIT_MULTITHREADED,
        );
    }
    let manager = match GlobalSystemMediaTransportControlsSessionManager::RequestAsync() {
        Ok(op) => match op.get() {
            Ok(m) => m,
            Err(_) => {
                send_media_key(0xB1); // VK_MEDIA_PREV_TRACK
                return true;
            }
        },
        Err(_) => {
            send_media_key(0xB1);
            return true;
        }
    };

    if let Some(session) = get_target_session(&manager) {
        let is_prev_enabled = session
            .GetPlaybackInfo()
            .ok()
            .and_then(|p| p.Controls().ok())
            .and_then(|c| c.IsPreviousEnabled().ok())
            .unwrap_or(false);

        if is_prev_enabled {
            if let Ok(op) = session.TrySkipPreviousAsync() {
                if let Ok(res) = op.get() {
                    if res {
                        return true;
                    }
                }
            }
        }
    }
    // Fallback hardware multimedia key
    send_media_key(0xB1);
    true
}

/// Ubah posisi lagu (Seek)
pub fn seek_to_position(seconds: u64) -> bool {
    unsafe {
        let _ = windows::Win32::System::Com::CoInitializeEx(
            None,
            windows::Win32::System::Com::COINIT_MULTITHREADED,
        );
    }
    let manager = match GlobalSystemMediaTransportControlsSessionManager::RequestAsync() {
        Ok(op) => match op.get() {
            Ok(m) => m,
            Err(_) => return false,
        },
        Err(_) => return false,
    };

    if let Some(session) = get_target_session(&manager) {
        let hundred_nanos = (seconds as i64) * 10_000_000;
        if let Ok(op) = session.TryChangePlaybackPositionAsync(hundred_nanos) {
            return op.get().unwrap_or(false);
        }
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_fetch_media() {
        let info = fetch_current_media();
        println!("FETCHED MEDIA AFTER TOGGLE: {:?}", info);
        assert!(info.has_session);
        assert_eq!(info.app_name, "Spotify");
    }

    #[test]
    fn test_toggle_play() {
        let res = toggle_play_pause();
        println!("Toggle play result: {}", res);
    }
}



