#
# ~/.bashrc
#

# If not running interactively, don't do anything
[[ $- != *i* ]] && return

alias ls='ls --color=auto'
alias grep='grep --color=auto'
PS1='[\u@\h \W]\$ '
export QT_QPA_PLATFORM=wayland
export LIBVA_DRIVER_NAME=i965
export PATH=/home/sagiri/.local/bin:$PATH
export PATH=/home/sagiri/.local/bin:$PATH
