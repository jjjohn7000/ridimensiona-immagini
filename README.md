# Ridimensiona Immagini

Programma per Windows che ridimensiona immagini in serie, in pixel o per peso dei file.
Tutto avviene sul computer: nessun file viene inviato su Internet.

## Scaricare il programma

Vai alla pagina **[Versioni (Releases)](https://github.com/jjjohn7000/ridimensiona-immagini/releases/latest)**,
scarica `RidimensionaImmagini_Setup.exe` dalla sezione *Assets* e avvialo: installa il programma sul tuo computer, nel menu Start e (a scelta) sul desktop, senza bisogno di essere amministratore. Si disinstalla da *Impostazioni > App*.

Il programma controlla da solo, all'avvio, se è disponibile una versione più recente e la installa con un clic (scarica il nuovo Setup, ne verifica l'impronta SHA-256 e riapre il programma).

> Al primo avvio Windows potrebbe mostrare l'avviso *"Windows ha protetto il PC"*, perché il programma non è
> firmato digitalmente: scegli **Ulteriori informazioni → Esegui comunque**.

### Su un altro PC, anche senza internet

Dal programma: **Aiuto > Crea pacchetto di installazione...** salva uno zip con il programma, `INSTALLA.bat` e le istruzioni.
Sul nuovo PC basta estrarlo e fare doppio clic su `INSTALLA.bat`: copia il programma in `C:\Portable\Ridimensiona Immagini` e crea l'icona sul Desktop
e nel menu Start, senza permessi di amministratore. Se il programma c'è già lo aggiorna; se è installato con il Setup, chiede se sostituirlo.
Il pacchetto non contiene i tuoi dati: profili e impostazioni restano sul tuo PC.

## Cosa fa

- **Un solo elenco per immagini e cartelle** (anche mescolate e trascinate), con le sottocartelle e la struttura delle cartelle mantenuta.
- **Ferma e cartelle grandi**: la ricerca delle immagini avviene in secondo piano e il pulsante Ferma interrompe l'elaborazione in qualsiasi momento.
- **Dimensioni in pixel**: adatta, riempi e ritaglia, deforma; oppure mantiene le dimensioni originali.
- **Peso dei file**: peso massimo per ogni immagine e/o peso massimo totale di tutte le immagini, con scelta
  automatica della qualità.
- **Anteprima della qualità**: originale e risultato affiancati al 100%, in una cornice che si sposta e si
  ridimensiona con il mouse, per vedere prima di salvare quanto si perde (riquadri affiancati).
- **Profili e impostazioni ricordate**: salvi le impostazioni con un nome e le richiami in un clic.
- **Nomi dei file** a scelta (suffisso, nuovo nome + numero, data di scatto + numero), avviso se i file esistono già, nitidezza dopo la riduzione,
  correzione della rotazione e, se vuoi, scelta separata di dati della foto e GPS da togliere o tenere.
- **Tema chiaro, scuro o automatico** (segue quello di Windows), dal menu Opzioni > Tema.
- **Finestra semplice**: le opzioni usate di rado stanno nel menu Opzioni > "Opzioni avanzate", i profili nel menu Profili.
- **Finestra adattabile**, esempio dei nomi dei file, rapporto finale salvabile e salto delle immagini già a posto.
- **Molti formati**: JPEG, PNG, HEIC/HEIF (iPhone), WebP, AVIF, TIFF, BMP, GIF, JPEG 2000, PSD e altri.
- **Aggiornamenti automatici** e guida completa (tasto F1).

## Per chi sviluppa

Il programma è un unico file Python: `RidimensionaImmagini.py` (Python 3.9 o successivo).

```
py -m pip install pillow pillow-heif tkinterdnd2
py RidimensionaImmagini.py
```

L'icona si disegna con `crea_icona.py` (uccellino bianco su tavoletta verde). Il programma si compila come cartella con `RidimensionaImmagini.spec` e si impacchetta con Inno Setup (`RidimensionaImmagini.iss`); lo fa in automatico GitHub. Per creare l'eseguibile singolo su Windows basta avviare `Crea_EXE.bat`, che usa `RidimensionaImmagini.spec` e alla fine
esegue la prova automatica (`RidimensionaImmagini.exe --autotest risultato.txt`).

### Pubblicare una nuova versione

1. Aggiorna `APP_VERSION` (es. `"0.9.5 beta"`) e aggiungi le novità in cima a `CHANGELOG`, all'inizio di
   `RidimensionaImmagini.py`.
2. Carica la modifica su `main`.
3. GitHub crea da solo l'eseguibile su Windows, l'etichetta (es. `v0.9.5-beta`) e la versione con le novità
   (`.github/workflows/rilascio.yml`). Chi usa il programma la riceve all'avvio successivo.
   Se il numero di versione non cambia, non viene pubblicato nulla.

## Licenza

Copyright © 2026 Giovanni Orlando — distribuito con licenza [GNU AGPL-3.0](LICENSE).
Il programma usa [Pillow](https://python-pillow.org/), [pillow-heif](https://github.com/bigcat88/pillow_heif)
e [tkinterdnd2](https://github.com/Eliav2/tkinterdnd2).
La finestra Informazioni usa i caratteri [Jost](https://github.com/indestructible-type/Jost) ed
[EB Garamond](https://github.com/octaviopardo/EBGaramond12), con licenza SIL Open Font License 1.1
(i testi delle licenze sono nella cartella `font`).
