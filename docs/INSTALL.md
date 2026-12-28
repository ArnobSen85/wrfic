# Installing wrfic

This guide assumes you have never installed anything from the terminal before. It takes about 5 minutes.

## What you need

- A computer with **Ubuntu 22.04 or newer** (24.04 is fine)
- An internet connection
- Free disk space for the data: each GFS file is about **0.5 GB**, so a 3-day run (23 files) needs about **12 GB**

## Step 1: Open a terminal

Press **Ctrl + Alt + T** on your keyboard. A window with a blinking cursor opens. This is the terminal.

In the steps below, copy each grey box, paste it into the terminal with **Ctrl + Shift + V**, and press **Enter**.

## Step 2: Check your Python version

```bash
python3 --version
```

You should see `Python 3.10` or a higher number (for example `Python 3.12.3`).
If you see `Python 3.9` or lower, your Ubuntu is too old for wrfic. Upgrade Ubuntu first.

## Step 3: Install the helper program

```bash
sudo apt update
sudo apt install pipx
```

- It asks for **your computer password**. When you type it, **nothing appears on the screen**, not even dots.
  This is normal. Type it and press Enter.
- If it asks `Do you want to continue? [Y/n]`, type `y` and press Enter.

## Step 4: Let your terminal find installed programs

```bash
pipx ensurepath
```

Now **close the terminal window and open a new one** (Ctrl + Alt + T). This step only works after reopening.

## Step 5: Install wrfic

```bash
pipx install wrfic
```

Wait until you see `done! ✨ 🌟 ✨`.

## Step 6: Check it works

```bash
wrfic --version
```

If you see something like `wrfic 1.1.1`, you are done. See the [User guide](USER_GUIDE.md) to start downloading.

## Step 7 (optional): Turn on Tab completion

```bash
wrfic completion --install
```

Open a new terminal. Now pressing **Tab** completes wrfic's commands and options for you.

---

## Another way: install with apt

If you prefer `apt`, two commands download the newest `.deb` and install it:

```bash
wget https://github.com/ArnobSen85/wrfic/releases/latest/download/wrfic.deb
sudo apt install ./wrfic.deb
```

You can also download it by hand from the [latest release](https://github.com/ArnobSen85/wrfic/releases/latest),
under **Assets**.

Tab completion is included. To remove it: `sudo apt remove wrfic`.
Updates are not automatic: run the same two commands again when a new version comes out.

Use **one** way, pipx or the `.deb`, not both. If you have both, the pipx one is used.

---

## Updating to a newer version

```bash
pipx upgrade wrfic
```

## Removing wrfic

```bash
pipx uninstall wrfic
```

Your downloaded data is not touched.

---

## If something goes wrong

| What you see | What to do |
|---|---|
| `wrfic: command not found` | Run `pipx ensurepath`, then **close and reopen** the terminal. |
| Right after installing or removing, `wrfic` is not found or runs an old copy | That terminal still remembers the old place. Open a new terminal, or run `hash -r`. |
| `pipx: command not found` | Step 3 did not finish. Run it again. |
| `Unable to locate package pipx` | Run `sudo apt update` first, then step 3 again. Ubuntu 20.04 and older do not have pipx: upgrade Ubuntu. |
| `requires a different Python` | Your Python is older than 3.10 (see step 2). |
| Anything else | Copy the whole message and open an issue at https://github.com/ArnobSen85/wrfic/issues |
