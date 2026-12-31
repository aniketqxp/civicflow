# CivicFlow safe portfolio candidate - exact manifest

Base: `cd90d52` (original browser-only replay). No deployment, new experiment or live service was used. The public export is exactly the six files below; open `civicflow-release/index.html` from disk. Other repository files and Git history are outside this publication boundary and may contain unredacted originals. Do not publish the repository as this candidate.

## Public export

| File | Bytes | SHA-256 |
|---|---:|---|
| `civicflow-release/.gitattributes` | 61 | `e5ad03a68e1f69b2e992ab40857750241c07d4b6fdbbdc2499371946584d61b2` |
| `civicflow-release/index.html` | 2446510 | `d6fbc8e53f52e89f2606f67f60a4752bf01e5f0761aea8e7fe32039e0dc6c37e` |
| `civicflow-release/about.html` | 4110 | `2a4989a797d2adb8710395bb59150a8a8abedd25afca6a7eb48a1f08357e085e` |
| `civicflow-release/capture-refused.jpg` | 214038 | `947c3d1f3ca04a2f7692dce7fa2642e32836b229b1be559a2b4bc9f5a35c544e` |
| `civicflow-release/capture-saved.jpg` | 226767 | `099d8337671a48c6e4c91f063fe1f4f7a550d1c8868cdb774aef33e13e508534` |
| `civicflow-release/RELEASE.md` | 2255 | `a58896aadc16ee0cdb8bd07d7cb39be30901f234768b83134a513b3e0c489322` |

## Redacted source image fixtures

These ten source PNGs correspond to the copies embedded in `index.html`; they are retained for review and are not needed to run the export.

| File | Bytes | SHA-256 |
|---|---:|---|
| `imgs/img1.png` | 1896621 | `24bc5f5fb16d5cee569988478f576129f40f8b28febe6d1ff91a6741dddd523b` |
| `imgs/img2.png` | 1823463 | `f40e0618142a746e8abf37e62fd8eeae9c3677816adde001f45783dab87aaf00` |
| `imgs/img3.png` | 899197 | `aa86ca21ff0d45e446371d8ab83a8845815a76a47c6d0bd647b01dc6fd530310` |
| `imgs/img4.png` | 839565 | `ba00a5e5e09d59ec3aaa5f3a0398af1bf8a14a9815cf8600532b7448fcaab45f` |
| `imgs/img5.png` | 1854048 | `e93372f564624ebf70be90262a2e881e0ae3536e4a3788e43895db0625c39398` |
| `imgs/IDL-001_2026-11-05.png` | 2147221 | `c9d367007d516df1cf2b9e75e7e5357e94c7d226a2ccd307cc08fea1b6eb6312` |
| `imgs/IDL-002_2026-11-06.png` | 2170460 | `cbdb755679b9b6725b909a8dd9cec88cd3b06e5ae00111a196b7b30f6d80758f` |
| `imgs/IDL-003_2026-11-09.png` | 2131019 | `9785cbc63a21f507c6a4fe0eba1b8e42f218c6137d633a206c0849199c06d59d` |
| `imgs/IDL-004_2026-11-10.png` | 2064165 | `de823854bad35c277c3ed289a262fd754215c8c847812799a305826dd8877de2` |
| `imgs/IDL-005_2026-11-11.png` | 2093927 | `3f7de6f835b42c399208e0876b14a1eb40e1adeece4283ca82dfffa3791af92d` |

## Review captures

The screenshots below are of this updated export, captured locally in headless Chrome at 1440x900 and emulated 390x844 respectively. The desktop shows the recorded result; the mobile shows the top of the replay. They are review artifacts, not additional site files.

| File | Bytes | SHA-256 |
|---|---:|---|
| `final-review/desktop.jpg` | 105541 | `8ef8c4fcb920816daa8d5c6507697400278a68ceb437588cf54f56e4da6f82a3` |
| `final-review/mobile.jpg` | 32373 | `870e1ecccb25a3bafe64c0a15f4e90e941c4b46839e89fe5bf7474c98d3baf4b` |

## Changes and verification

The ten images have opaque, labelled masks covering identifying names, signatures, addresses, work locations, contact and project details. Embedded copies were regenerated from those masked PNGs. The original-app refused and saved captures were covered after capture, including thumbnails, without changing the result panels. The recorded inspector name was redacted in both raw and normalized replay metadata. Teammates are credited by role; Aniket's contribution remains named.

Compared with the base replay, all ten recorded extraction objects and submission results are identical except for the inspector raw/value redactions; the images were replaced. `node civicflow-release-tools/verify.mjs` passed 20 checks: five tickets and five logs at each viewport, review and recorded-result behavior, edited-value refusal, layout, capture loading, no network requests and no page errors. This verifies the updated static export; it does not assess the original extraction model's accuracy. The original build script is not a reproduction path for this candidate because it recreates unredacted captures.

This manifest does not hash itself. SHA-256 values cover exact file bytes.
