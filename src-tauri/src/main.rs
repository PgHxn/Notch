// Prevents additional console window on Windows in release, DO NOT REMOVE!!
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

// Updated One UI 9 island release binary
fn main() {
    windows_island_lib::run();
}
