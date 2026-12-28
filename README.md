# FixMaster

Strumenti per far funzionare i port di PortMaster su ZyperOS.

## `libs/`

Librerie di sistema aarch64 che alcuni port danno per presenti e che l'immagine di ZyperOS non ha. FixMaster le scarica **una alla volta**, solo se un port le chiede, e verifica lo SHA-256 di `libs/INDEX.tsv`.

Non sono nostre: sono copiate senza modifiche dai pacchetti ufficiali Debian 11 (bullseye) arm64 e mantengono le loro licenze. Provenienza, versioni, sorgenti e licenze sono in [`libs/THIRD_PARTY.md`](libs/THIRD_PARTY.md); i testi di copyright dei pacchetti sono in `libs/licenses/`.
