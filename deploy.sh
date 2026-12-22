#!/bin/bash
# Sends SolarClock to the Pi and installs it. Run this on your Mac, from this folder:
#
#   bash deploy.sh                          # Pi named solarclock.local; asks for your username
#   bash deploy.sh you@solarclock.local     # or name the user and Pi yourself
#   bash deploy.sh --full                   # rerun the whole installer
#
# First time: copies the folder over, runs install.sh on the Pi and reboots it.
# After that: copies your changes (config.toml, say) and restarts the clock.
set -eu

FULL=0
TARGET=""
for arg in "$@"; do
  case "$arg" in
    --full) FULL=1 ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    -*) echo "Unknown option: $arg (try --help)"; exit 1 ;;
    *) TARGET="$arg" ;;
  esac
done
TARGET="${TARGET:-solarclock.local}"
# A bare Pi name like "solarclock" needs ".local" on a Mac, unless ~/.ssh/config defines it.
host_part="${TARGET#*@}"
case "$host_part" in
  *.*|localhost) ;;
  *)
    if ! ssh -G "$host_part" 2>/dev/null | grep -qi "^hostname .*\." ; then
      TARGET="${TARGET%$host_part}$host_part.local"
    fi
    ;;
esac
case "$TARGET" in
  *@*) ;;
  *)
    read -r -p "Username on the Pi [${USER:-pi}]: " pi_user
    TARGET="${pi_user:-${USER:-pi}}@$TARGET"
    ;;
esac
HOST="${TARGET#*@}"

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
CTL_DIR="$(mktemp -d /tmp/solarclock-ssh.XXXXXX)"
CTL="$CTL_DIR/ctl"
# One shared connection, so the password is asked for only once.
SSH_OPTS="-o ControlPath=$CTL -o StrictHostKeyChecking=accept-new -o ConnectTimeout=30"

cleanup() {
  ssh -o ControlPath="$CTL" -O exit "$TARGET" >/dev/null 2>&1 || true
  rm -rf "$CTL_DIR"
}
trap cleanup EXIT

say() { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }

say "Looking for $HOST on your network"
tries=0
while :; do
  if out="$(ssh $SSH_OPTS -o BatchMode=yes "$TARGET" true 2>&1)"; then
    break
  fi
  case "$out" in
    *"Permission denied"*|*"Too many authentication failures"*)
      break ;;  # it's up and wants a password
    *"IDENTIFICATION HAS CHANGED"*|*"Host key verification failed"*)
      echo "This Pi has a new SSH key, which is normal after re-flashing the card."
      echo "Clear the old one, then run this again:"
      echo "  ssh-keygen -R $HOST"
      exit 1 ;;
  esac
  case "$out" in
    *"Could not resolve hostname"*|*"nodename nor servname"*)
      echo "Can't find \"$HOST\" on the network:"
      echo "  $out"
      echo "Try the Pi's IP address instead, e.g.  bash deploy.sh ${TARGET%@*}@192.168.1.50"
      exit 1 ;;
  esac
  tries=$((tries + 1))
  if [ "$tries" -eq 1 ]; then
    echo "Not answering yet:"
    echo "  $out"
    echo "A first boot on a Pi Zero can take 5-10 minutes; waiting..."
  fi
  if [ "$tries" -ge 60 ]; then
    echo
    echo "Couldn't reach $HOST. Last error:"
    echo "  $out"
    echo "Check that the Pi is powered and on the same Wi-Fi as this Mac, that the"
    echo "hostname matches what you set in Raspberry Pi Imager, and (macOS 15+) that"
    echo "Terminal is allowed under System Settings > Privacy & Security > Local Network."
    exit 1
  fi
  sleep 10
done

say "Connecting to $TARGET (enter the Pi's password if asked)"
ssh $SSH_OPTS -o ControlMaster=yes -o ControlPersist=900 -fN "$TARGET"

say "Copying SolarClock to the Pi"
# Leave macOS extended attributes behind (the Pi's tar ignores them anyway).
NO_XATTRS="--no-xattrs"
tar -cf /dev/null $NO_XATTRS -C "$APP_DIR" config.toml >/dev/null 2>&1 || NO_XATTRS=""
(cd "$APP_DIR" && COPYFILE_DISABLE=1 tar -czf - $NO_XATTRS \
    --exclude .venv --exclude __pycache__ --exclude '*.png' --exclude .git .) \
  | ssh $SSH_OPTS "$TARGET" \
      'mkdir -p ~/solarclock && tar -xzf - -C ~/solarclock --no-same-owner --warning=no-unknown-keyword'

if [ "$FULL" -eq 0 ] && ssh $SSH_OPTS "$TARGET" \
    'test -x ~/solarclock/.venv/bin/python && systemctl is-enabled --quiet solarclock'; then
  say "Already installed; restarting the clock with your changes"
  ssh $SSH_OPTS -t "$TARGET" 'sudo systemctl restart solarclock'
  say "Done. The screen redraws in about half a minute."
  exit 0
fi

say "Running the installer on the Pi (10-20 minutes on a Pi Zero; keep this window open)"
if ! ssh $SSH_OPTS -t "$TARGET" 'cd ~/solarclock && AUTO_REBOOT=1 bash install.sh'; then
  echo
  echo "The installer stopped with an error (shown above). Fix it and run this again."
  exit 1
fi
say "All set. If the Pi is rebooting, the clock appears a few minutes after it comes back."
