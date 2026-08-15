#!/bin/bash

set -e

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_DIR="$HOME/.config"
BACKUP_DIR="$HOME/.config/dotfiles-backup/$(date +%Y%m%d-%H%M%S)"

usage() {
    echo "Usage: $0 {sway|waybar|cava|kitty|fuzzel|micro|mpv|shell|all}"
    exit 1
}

backup_existing() {
    local target="$1"

    if [ -e "$target" ] || [ -L "$target" ]; then
        mkdir -p "$BACKUP_DIR"
        echo "Backing up existing: $target"
        mv "$target" "$BACKUP_DIR/"
    fi
}

install_config() {
    local name="$1"

    if [ ! -d "$REPO_DIR/config/$name" ]; then
        echo "ERROR: config/$name does not exist."
        exit 1
    fi

    local target="$CONFIG_DIR/$name"

    backup_existing "$target"

    mkdir -p "$CONFIG_DIR"
    cp -a "$REPO_DIR/config/$name" "$CONFIG_DIR/"

    echo "Installed: $name"
}

install_file() {
    local name="$1"
    local source="$REPO_DIR/home/$name"
    local target="$HOME/$name"

    if [ ! -f "$source" ]; then
        echo "ERROR: home/$name does not exist."
        exit 1
    fi

    backup_existing "$target"

    cp -a "$source" "$target"

    echo "Installed: $name"
}

install_shell() {
    install_file ".bashrc"
    install_file ".bash_profile"
    install_file ".zshrc"
    install_file ".xinitrc"
    install_file ".gitconfig"

    install_file "fast_rgb.sh"
    install_file "reactive_rgb.sh"
    install_file "rgb.sh"
    install_file "toggle_rgb.sh"
}

install_all() {
    install_config "sway"
    install_config "waybar"
    install_config "cava"
    install_config "kitty"
    install_config "fuzzel"
    install_config "micro"
    install_config "mpv"
    install_shell

    echo
    echo "All dotfiles installed."
}

case "${1:-}" in
    sway)
        install_config "sway"
        ;;
    waybar)
        install_config "waybar"
        ;;
    cava)
        install_config "cava"
        ;;
    kitty)
        install_config "kitty"
        ;;
    fuzzel)
        install_config "fuzzel"
        ;;
    micro)
        install_config "micro"
        ;;
    mpv)
        install_config "mpv"
        ;;
    shell)
        install_shell
        ;;
    all)
        install_all
        ;;
    *)
        usage
        ;;
esac

if [ -n "${BACKUP_DIR:-}" ] && [ -d "$BACKUP_DIR" ]; then
    echo
    echo "Previous configuration backup:"
    echo "$BACKUP_DIR"
fi
