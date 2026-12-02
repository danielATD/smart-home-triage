# smart-home-triage

[![CI](https://github.com/danielATD/smart-home-triage/actions/workflows/ci.yml/badge.svg)](https://github.com/danielATD/smart-home-triage/actions/workflows/ci.yml)

A small tool for remote support of smart homes. The agent walks a decision tree with the customer on the
call, and at the end the tool writes two things: a ticket for the field technician with the full diagnostic
story, and a short message for the customer in plain English. Personal data is masked before anything is
saved. It also includes network checks (gateway, internet, DNS, DHCP and mDNS discovery) that run on a
real home network.

Python 3.10+, standard library only. 42 tests run in CI on Python 3.10 to 3.13.

## Why I built it

I wanted to show how I would work a remote smart-home support queue: find out fast what kind of problem it
is, keep the customer going with a Plan B, and leave notes so good that the technician who drives out does
not have to ask the same questions again.

What it is and what it is not:

- The trees are vendor-neutral. They talk about "the lighting bridge" or "the recorder", not a specific
  brand. I have not worked with Control4, Crestron, Savant or Lutron systems, and the tool does not connect
  to any of them.
- The network checks are real and I ran them on my own home network (output below).
- My support experience comes from looking after the websites and the Linux server of my clients, where I
  am the person they message when something breaks.

## The seven trees

| System | Starts with | Outcomes |
| --- | --- | --- |
| Network and Wi-Fi | Is every device offline, or only some? | 7 |
| Multiroom audio | One room or every room? | 6 |
| Video and TV (HDMI, CEC, sources) | Is there any picture at all? | 5 |
| Lighting control | Do the wall keypads fail too, or only the app? | 4 |
| Cameras and recorder (NVR) | All cameras missing, or only some? | 4 |
| Access control and smart locks | Is the customer locked out right now? | 4 |
| Thermostats and climate | Does the thermostat itself respond? | 3 |

Every outcome has the same six fields, and the validator refuses a tree where one is missing:

- `finding`: what is wrong, in technical terms, for the team.
- `severity`: low, medium or high.
- `resolved_remotely`: true or false.
- `plan_b`: what keeps the customer going today (use the keypad, the physical key, a cable to the modem).
- `field_action`: what the technician should check or replace, and `tools` to bring.
- `customer_message`: the explanation for the customer, with no jargon.

The first question in each tree is the one that splits the problem in half (one device or all of them,
the app or the wall keypad). Each question can carry a `how_to_check` line that tells the agent how to
confirm the answer with someone who is not technical, for example "ask for a photo of the modem lights".

The trees are JSON files in `triage/trees/`, so a technician can add a branch without touching the code.
The validator checks that every link points to a real node, that every node can be reached and that
there are no loops.

## Usage

```
python -m triage systems                 # list the trees
python -m triage ask network             # walk a tree live during a call
python -m triage ticket scenarios/04-cameras-offline-one-switch.json
python -m triage ticket scenarios/04-cameras-offline-one-switch.json --json
python -m triage demo                    # a ticket for every example scenario
python -m triage lint                    # jargon and sentence length in customer messages
python -m triage netcheck                # network checks on the network you are on
```

## The ticket

A scenario file is what the agent captured on the call: the system, the answers, what the customer said
and the agent's notes. `ticket` turns it into a ticket like [docs/sample-ticket.md](docs/sample-ticket.md):

- the customer appears only as a reference (`CUST-B32B024F`, a hash of the account number),
- the diagnostic story lists each question, the answer and how it was checked, in order,
- the finding, the Plan B, what the technician should do and what to bring,
- the network evidence, when the agent ran `netcheck`,
- the message that went to the customer.

The six example scenarios in `scenarios/` use made-up customers, with fake names, phone numbers, emails,
a Wi-Fi password and gate codes on purpose, so you can see the masking work.

## Privacy

`triage/privacy.py` runs on every free-text field before the ticket exists:

- Names, street addresses and account numbers from the customer record are replaced by labels.
- Emails and phone numbers become `[EMAIL]` and `[PHONE]`.
- Passwords, Wi-Fi keys, PINs and door, gate or alarm codes become `[REDACTED]`
  (`gate code is 4471` becomes `gate code is [REDACTED]`).
- MAC addresses keep the vendor half (`5C:AA:FD:XX:XX:XX`): enough to know the brand of the device, not
  enough to identify it.
- Private LAN addresses stay (`192.168.1.43` helps the technician), public addresses become `[PUBLIC-IP]`.

After masking, `ticket.build` checks the whole ticket again and refuses to produce it if anything personal
is still there. The tests confirm that no value from any scenario's customer record reaches its ticket.

This is pattern matching, so it will miss things a person would catch: a name the customer mentions that
is not in the record, for example. It is a safety net, not a replacement for not writing secrets down.

## Plain English for the customer

`python -m triage lint` fails if a customer message uses a term from a list of 24 (DHCP, DNS, HDMI-CEC,
PoE, NVR, firmware, latency and so on) or has a sentence longer than 25 words. The list maps each term to
a plain version ("DNS" is "the step that turns website names into places to go"). Every message in the
trees passes, and CI runs the check.

## Network checks

`triage/netdiag.py`, no root needed:

- **Address and DHCP:** reads the address the machine uses. A `169.254.x.x` address means it asked for an
  address and DHCP never answered.
- **Gateway:** default route from `/proc/net/route`, or `ip route` / `route` on other systems.
- **Ping:** to the router and to the internet, with loss, average and jitter (how uneven the delay is).
  Falls back to timing a TCP connection where ping is missing or blocked.
- **DNS:** resolves names through the system resolver and times each one.
- **mDNS / DNS-SD discovery:** builds the query packet by hand and asks the local network which services
  it announces (AirPlay, Google Cast, Spotify Connect, HomeKit, Matter, printers). This is the same
  discovery that multiroom speakers and casting depend on, so it tells you if the phone and the speakers
  can see each other.

Output on my own network (2 December 2026):

```
- private address from the router: DHCP worked
- router: ok (avg 2.046 ms)
- internet: ok (avg 11.118 ms)
- dns example.com: ok in 26.3 ms
- dns github.com: ok in 3.1 ms
- mdns: 1 devices answered, 1 service types
  _services._dns-sd._udp.local: 1
```

Thresholds: loss over 2%, more than 20 ms average to the router or more than 100 ms to the internet is
flagged. The mDNS packet parser is tested with a crafted response that uses name compression, and it
refuses a compression loop.

## Tests

```
python -m unittest discover -s tests -v
```

42 tests: every leaf of every tree is reached by a walk, broken trees are rejected (missing link, loop,
unreachable node, incomplete outcome), the masking cases above, every scenario builds a clean ticket, ping
output from Linux and macOS, the routing table, the mDNS packets, and TCP and DNS checks against
localhost. CI also builds every example ticket and runs `netcheck` on the GitHub runner.

## How it was built

I wrote it with Claude Code as a coding assistant. The trees come from general troubleshooting steps and
from what I see on my own network and server, and I checked every tree path, every ticket and the network
checks by running them. Corrections from people who do this work in the field are welcome.

## License

MIT
