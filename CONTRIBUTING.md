# Contributing

Bug reports, ideas and pull requests are welcome.

- **Found a bug?** Open an issue with the steps to see it, your Windows version and your phone. The server log helps: right-click the icon next to the clock and select **Open server log**. Remove names and addresses you don't want to share.
- **Found a security problem?** Please don't open an issue. Report it privately, as [SECURITY.md](SECURITY.md) explains.
- **Want to change the code?** [Run from source](docs/Run-from-source.md) shows how to start it. For a bigger change, open an issue first, so we can agree on it.

Before a pull request:

1. Run `python -m unittest discover tests`. The tests never type on your PC or change it.
2. Add a test if you change who may connect or what a phone may do.
3. Try the page upright and sideways, on a phone if you can.

Please keep it small and simple. New packages need a good reason, because every one of them ends up in a program that can control a PC.
