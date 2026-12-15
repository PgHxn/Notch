mod window;
mod commands;
mod media;
mod audio;
mod brightness;
mod hud;
mod connectivity;
mod nightlight;
mod startup;
mod system;
mod notifications;
mod file_ops;
#[cfg(feature = "xena")]
mod xena;
#[cfg(feature = "xena")]
mod xena_core;

use tauri::Manager;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    // Notch kedua (mis. auto-start lalu diklik lagi) langsung berhenti.
    if !startup::claim_single_instance() {
        return;
    }
    let builder = tauri::Builder::default().plugin(tauri_plugin_store::Builder::new().build());
    // Push-to-Talk Xena: hanya build Full.
    #[cfg(feature = "xena")]
    let builder = builder.plugin(tauri_plugin_global_shortcut::Builder::new().build());

    builder
        .setup(|app| {
            #[cfg(feature = "xena")]
            app.manage(xena::PttState::default());
            #[cfg(feature = "xena")]
            {
                app.manage(xena_core::CoreState::default());
                xena_core::autostart(app.handle());
            }

            let win = app.get_webview_window("main").unwrap();
            window::setup_island_window(&win);
            window::start_smart_dodge_monitor(app.handle().clone());
            hud::start_hud_monitor(app.handle().clone());
            system::start_system_monitor(app.handle().clone());
            notifications::start_notification_monitor(app.handle().clone());

            startup::refresh_autostart();

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            commands::set_ignore_cursor,
            commands::update_island_size,
            commands::get_system_info,
            commands::get_cursor_direction,
            commands::get_media_info,
            commands::media_toggle_play,
            commands::media_next,
            commands::media_prev,
            commands::media_seek,
            commands::get_media_app_volume,
            commands::set_media_app_volume,
            commands::get_laptop_volume,
            commands::set_laptop_volume,
            commands::toggle_laptop_mute,
            commands::get_laptop_brightness,
            commands::set_laptop_brightness,
            commands::open_windows_settings,
            commands::set_keep_awake,
            commands::get_wifi_info,
            commands::get_wifi_networks,
            commands::set_wifi_enabled,
            commands::connect_wifi,
            commands::disconnect_wifi,
            commands::get_bluetooth_info,
            commands::set_bluetooth_enabled,
            commands::connect_bluetooth_device,
            commands::get_microphone_mute,
            commands::get_microphone_volume,
            commands::set_microphone_volume,
            commands::toggle_microphone_mute,
            commands::get_night_light,
            commands::toggle_night_light,
            commands::get_notch_hidden,
            commands::toggle_notch_hidden,
            commands::get_system_stats,
            commands::get_laptop_notifications,
            commands::remove_laptop_notification,
            commands::clear_all_laptop_notifications,
            commands::mark_laptop_notifications_read,
            commands::get_do_not_disturb,
            commands::set_do_not_disturb,
            commands::toggle_do_not_disturb,
            commands::open_notification_app,
            commands::send_test_notification,
            commands::is_wiztree_installed,
            commands::open_wiztree,
            commands::get_file_info,
            commands::compress_image,
            commands::convert_image,
            commands::convert_document,
            commands::open_notch_folder,
            commands::get_notch_root_path,
            commands::show_item_in_folder,
            commands::pick_file,
            commands::open_external_url,
            commands::get_device_location,
            #[cfg(feature = "xena")]
            xena::xena_session,
            #[cfg(feature = "xena")]
            xena::open_xena_settings,
            #[cfg(feature = "xena")]
            xena::close_xena_settings,
            #[cfg(feature = "xena")]
            xena::xena_exclude_from_capture,
            #[cfg(feature = "xena")]
            xena::xena_set_ptt,
            #[cfg(feature = "xena")]
            xena_core::xena_core_status,
            #[cfg(feature = "xena")]
            xena_core::xena_core_setup,
            #[cfg(feature = "xena")]
            xena::xena_get_enabled,
            #[cfg(feature = "xena")]
            xena::xena_set_enabled,
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
