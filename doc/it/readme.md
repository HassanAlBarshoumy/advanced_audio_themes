# Temi Audio Avanzati (Advanced Audio Themes)

Questo componente aggiuntivo offre un'esperienza audio immersiva per gli utenti dello screen reader NVDA riproducendo suoni per vari eventi dell'interfaccia utente. Consente la creazione, l'installazione e la personalizzazione di temi audio, migliorando il feedback uditivo dell'interfaccia utente.

## Caratteristiche

- **Effetti audio:** Riproduce suoni per eventi dell'interfaccia utente, come la focalizzazione sui controlli, la navigazione negli elenchi e altro ancora.
- **Audio 3D:** Utilizza Steam Audio per fornire audio posizionale 3D, dando un'idea della posizione dei controlli sullo schermo.
- **DSP audio avanzato:** Elaborazione audio in tempo reale che include potenziamento dei bassi (Bass Boost), noise gate, ritaglio del silenzio (Silence Trimming), normalizzazione intelligente del volume ed inviluppi fluidi (Smooth Envelopes).
- **Attenuazione audio (Ducking):** Abbassa automaticamente il volume del tema quando NVDA parla per garantire la chiarezza vocale.
- **Riverbero:** Aggiunge effetti di riverbero all'audio per un'esperienza più immersiva.
- **Temi personalizzabili:** Consente agli utenti di creare, installare e passare da un tema audio all'altro.
- **Audio Themes Studio V2:** Uno strumento integrato per creare nuovi temi audio o modificare quelli esistenti direttamente dal microfono o tramite trascinamento (drag & drop).
- **Formati audio estesi:** Supporto FFmpeg integrato per MP3, FLAC, OGG, M4A e altro.
- **Suoni di digitazione avanzati:** Simula la digitazione su una tastiera fisica con posizionamento audio spaziale, regolazione dinamica del volume in base alla velocità (velocity) e mappatura intelligente dei tasti per tasti speciali (Invio, Backspace, Spazio, Maiusc, Ctrl, Alt).
- **Digitazione contestuale:** Opzione per limitare la riproduzione dei suoni di digitazione solo all'interno dei campi di testo modificabili.
- **Barre di avanzamento intelligenti:** Variazione dinamica dell'intonazione (pitch shifting) per le barre di avanzamento (tonalità più alta = percentuale più alta).
- **Rilevamento del primo/ultimo elemento:** Riproduce uno specifico suono di "urto" (bump) quando si raggiunge il limite di un elenco o di un menu.
- **Segnale/Sonar audio:** Rilascia un segnale audio spaziale in qualsiasi punto dello schermo e naviga intorno per ascoltare echi sonar in tempo reale che ti guidano rispetto al segnale.
- **Navigazione avanzata:** Motori SentenceNav e BrowserNav integrati per una navigazione fluida nel testo e nel web senza conflitti con i tasti freccia.
- **Livello di navigazione:** Premi NVDA+Win+N per accedere a una modalità di navigazione rapida in cui i tasti freccia si muovono per frasi, paragrafi o altri elementi senza tenere premuti i modificatori.
- **Store dei temi nel cloud:** Scarica, ascolta in anteprima e installa i temi creati dalla comunità direttamente dall'interno di Audio Themes Studio.
- **Profili specifici dell'app:** Passa automaticamente a un tema audio e a un pacchetto di suoni di digitazione specifici in base all'applicazione attiva.

- **Suoni di Stato del Sistema (System Status Sounds):** Riproduce segnali audio per eventi a livello di sistema come variazioni di alimentazione CA, stato della batteria, connessione di dispositivi USB e connettività di rete.
- **Miglioramento Emoji:** Motore di elaborazione emoji che migliora la pronuncia e la gestione degli emoji nell'intera interfaccia.
- **Annunci degli Appunti:** Riproduce segnali audio quando si copia, taglia o incolla contenuto negli appunti.

## Sviluppo e Riconoscimenti

Lo sviluppo e il consolidamento di questo componente aggiuntivo sono iniziati all'inizio di maggio (precisamente il 3 maggio 2026) esclusivamente da parte di **Hassan AlBarshoumy**.

Tutto il refactoring del codice, i consolidamenti strutturali e le integrazioni della GUI (incluso Audio Themes Studio V2 e le finestre di dialogo delle impostazioni unificate) sono stati eseguiti per garantire la massima stabilità e compatibilità con NVDA 2026.1+.

**Sviluppatore principale e consolidatore:**
* Hassan AlBarshoumy

**Crediti e Ringraziamenti:**
Questo componente aggiuntivo ha beneficiato notevolmente della fusione e dello sviluppo di precedenti progetti open source nella comunità NVDA. Un ringraziamento speciale agli sviluppatori originali:
* **Ahmed Sami:** Sviluppatore originale del componente aggiuntivo navSounds (Navigation Sound Effects) e per i suoi contributi.
* **Musharraf Omer:** Sviluppatore originale del componente aggiuntivo Audio Themes 3D.
* **Tony Malykh:** Sviluppatore originale dei componenti aggiuntivi Earcons and Speech Rules, BrowserNav, SentenceNav e TextNav.
* **Austin Hicks e Bryan Smart:** Sviluppatori originali del componente aggiuntivo Unspoken.

**Contatti e aggiornamenti:** [https://t.me/HassanAlBarshoumy](https://t.me/HassanAlBarshoumy)

## Installazione

1. Scarica l'ultima versione del componente aggiuntivo dal canale ufficiale di Hassan.
2. Apri il file `.nvda-addon` scaricato.
3. NVDA ti chiederà di confermare l'installazione. Scegli "Sì".
4. Riavvia NVDA per completare l'installazione.

## Come si usa

### Abilitazione/Disabilitazione dei temi audio

Puoi abilitare o disabilitare la funzionalità dei temi audio nelle impostazioni di NVDA:

1. Apri il menu NVDA (NVDA+N).
2. Vai su "Preferenze" -> "Impostazioni".
3. Nella finestra di dialogo delle impostazioni, seleziona la categoria "Temi audio".
4. Seleziona o deseleziona la casella di controllo "Abilita temi audio".

### Selezione e gestione dei temi

- **Informazioni su un tema:** Fai clic sul pulsante "Informazioni" per visualizzare le informazioni sul tema selezionato.

### Panoramica delle schede delle impostazioni

Il pannello delle impostazioni Temi audio avanzati contiene diverse schede per personalizzare ogni aspetto dell'esperienza audio. Di seguito un approfondimento su ogni opzione disponibile:

#### La scheda Base: la prima scheda

È la scheda con cui si apre la finestra delle impostazioni. Contiene gli otto controlli che servono tutti i giorni, e nient'altro; le altre tredici schede restano come sono e contengono tutto il resto. Ogni controllo ha una riga che dice ciò che sentirai, e i controlli sono raggruppati per quando li senti, non per il nome della funzione che c'è dietro.

- **Il suono nel suo insieme**
  - **Abilita temi audio:** senza la spunta il componente aggiuntivo tace e NVDA parla solo con la propria voce.
  - **Seleziona tema:** l'insieme di suoni che dà a ogni elemento la propria voce.
  - **Volume temi audio:** quanto sono forti i suoni del componente, separatamente dalla voce; non ha effetto finché i suoni seguono il volume della voce.
- **Ciò che senti mentre ti muovi**
  - **Riproduci un suono per ogni ruolo all'interno di documenti e pagine web:** un suono diverso per ogni elemento: pulsante, collegamento, casella di controllo, intestazione.
  - **Riproduci i suoni del tema durante la navigazione con le frecce:** un tono breve con ogni riga che attraversi con le frecce.
  - **Riproduci i suoni del tema al passaggio del mouse:** un tono quando il mouse si ferma su un elemento, invece di leggerne il nome.
- **Ciò che senti mentre leggi e scrivi**
  - **Pronuncia ruoli durante il leggi tutto:** i suoni del tema continuano mentre NVDA legge una pagina da cima a fondo.
  - **Abilita suoni di digitazione:** un clic leggero con ogni lettera e un tono diverso per Spazio e Invio.

In cima alla scheda c'è una riga: «Otto opzioni, con una riga su ciò che sentirai. Tutto il resto è nelle schede successive.»

La pagina non aggiunge nessuna impostazione propria: ogni controllo qui è la stessa impostazione di quello sulla sua scheda avanzata, con la stessa chiave di configurazione, lo stesso valore predefinito e lo stesso comportamento. Cambiare un valore qui lo cambia là, e la scheda avanzata mostra ciò che ha impostato la pagina base.

In fondo alla pagina c'è il pulsante **Guida alla configurazione semplice**, e sotto una riga che dice che la guida pone una domanda su ciascuno di questi otto controlli e li imposta mentre rispondi.

##### La guida alla configurazione semplice

La guida è una finestra a sé, e il suo titolo è il nome del pulsante. Ti pone domande sugli otto controlli uno alla volta, nell'ordine in cui la scheda Base li mostra, e con parole che descrivono il suono che sentirai, non il nome dell'impostazione. Ogni risposta viene applicata nel momento in cui la scegli e senti il suono che quella risposta produce, così giudichi a orecchio invece che da una descrizione.

Come si apre:

1. Dal pulsante **Guida alla configurazione semplice**, in fondo alla scheda Base.
2. Da sola, una volta, al primo avvio dopo l'installazione del componente, e mai più da sola. Il fatto che si sia aperta è memorizzato nella configurazione di base di NVDA, quindi cambiare profilo non la fa tornare.

Quante domande fa:

- Otto, una per ogni controllo. La domanda sul tema viene saltata quando è installato un solo tema, quindi la guida ne pone sette.
- Se rispondi No a «Vuoi che il componente aggiuntivo produca suoni insieme a NVDA?», la guida si ferma a quella domanda e passa subito al riepilogo.

Come ci si muove:

- Il primo passo è un benvenuto che dice quante domande ci sono; premi **Inizia**.
- Ogni domanda è un gruppo di scelte, e la domanda è l'etichetta del gruppo, così NVDA la legge quando il focus arriva sul gruppo. Le frecce Su e Giù si spostano fra le risposte, e sceglierne una la applica subito.
- **Avanti** è il pulsante predefinito della finestra, quindi Invio prosegue da qualsiasi punto. **Indietro** torna a qualsiasi domanda precedente con la risposta che hai dato ancora selezionata.
- Nell'ultimo passo **Fatto** salva e chiude, e **Apri impostazioni** salva, chiude e apre la finestra delle impostazioni del componente.

Come si annulla e si riporta tutto indietro:

- Esc, il pulsante **Annulla** o la chiusura della finestra riportano tutti e otto i valori a com'erano all'apertura della guida, e lo dicono. Nulla viene salvato prima di premere **Fatto** o **Apri impostazioni**.

Che cosa dice il riepilogo:

- Una riga per ciascuno degli otto controlli: il nome breve e il valore in vigore. Poi una riga che dice che questi sono gli otto controlli della scheda Base nelle impostazioni di NVDA, e che ognuno si può cambiare lì.

Da sapere:

- La domanda sul volume offre quattro gradi: Molto basso, Basso, Media e Forte. Se il cursore sta fra due gradi, il passo dice il valore attuale su 100 e indica il grado più vicino.
- Quando una risposta spegne un suono, la guida dice ciò che non sentirai.
- Se il tema attivo non ha il file per il suono che un'anteprima dovrebbe riprodurre, la guida lo dice, e la risposta viene applicata lo stesso.
- Se la configurazione non si può salvare, la guida resta sul riepilogo e dice che non è cambiato nulla.

#### 1. Scheda Generale
- **Attiva i temi audio:** L'interruttore principale del motore dei temi audio.
- **Seleziona tema:** Un elenco per scegliere il tema audio attivo tra quelli installati.
- **Suoni opzionali:** Apre i pacchetti sonori opzionali scaricabili per questo componente e indica quanti sono disponibili.
- **Qualità audio:** Uno di tre gradi di elaborazione. «Leggera» disattiva audio 3D, riverbero, volume intelligente, inviluppo morbido, noise gate, enfasi dei bassi e taglio del silenzio, ed è la più leggera sui computer lenti. «Media» attiva volume intelligente, inviluppo morbido e taglio del silenzio. «Completa» attiva tutto, compresi audio 3D e riverbero.
- **Scorciatoia del segnale audio:** Quale tasto imposta un segnale: NVDA+Alt+B, che lascia NVDA+Shift+B al rapporto batteria; NVDA+Shift+B al posto di quel rapporto; oppure nessuna scorciatoia, e allora lo imposta il livello comandi.
- **Informazioni / Rimuovi / Aggiungi nuovo:** Gestisci i temi e installane uno nuovo da un file .atp o .zip.
- **Negozio dei temi:** Apre il negozio integrato per scaricare i temi della comunità.
- **Studio dei temi:** Apre lo studio per modificare o rimescolare il tema selezionato.
- **Anteprima:** Riproduce una sequenza di suoni di esempio del tema attivo.
- **Riproduci i suoni in modalità 3D:** Attiva l'elaborazione spaziale dell'audio.
- **Annuncia i ruoli:** Se NVDA annuncia ruoli come «pulsante» e «collegamento».
- **Annuncia i ruoli durante la lettura continua:** Se i ruoli vengono annunciati durante la lettura continua; il pulsante «Seleziona ruoli...» decide quali.
- **Usa il volume del sintetizzatore vocale:** Collega il volume dei temi a quello della voce di NVDA; senza la spunta si regola a mano.
- **Attenuazione audio:** Abbassa il volume dei temi mentre NVDA parla. Puoi scegliere le categorie e la percentuale.
- **Comportamento alternativo:** Che cosa succede quando manca il suono per un ruolo o per il primo o ultimo elemento: silenzio, un suono proprio o il primo suono disponibile.
- **I suoni di stato sopprimono il suono del ruolo:** Se un elemento ha un suono di stato, come una casella selezionata, il suono del ruolo non viene riprodotto, per non accumulare suoni.
- **Riproduci un suono per ogni ruolo dentro documenti e pagine web:** Disattivato per impostazione predefinita. Se attivo, ogni ruolo che NVDA annuncia dentro un documento o una pagina web riproduce il suo suono del tema, non solo le intestazioni. Un ruolo senza file proprio prende il suono della sua famiglia, quindi un pulsante di attivazione suona come pulsante; i ruoli senza famiglia, come il testo statico, le tabelle e le regioni, restano silenziosi, e il rapporto del tema dice quanti sono. I ruoli contenitore, come documento, paragrafo, sezione, cornice di testo, riquadro, finestra, applicazione e sconosciuto, seguono «Silenzia i suoni del tema per gli elementi contenitore», attivo per impostazione predefinita, e non suonano. Elenchi, tabelle, gruppi, regioni, articoli, punti di riferimento, moduli, menu e finestre di dialogo non sono contenitori e mantengono il loro suono. L'opzione funziona con il motore Earcons and Speech Rules attivo o disattivo, e la modifica vale dal successivo elemento senza riavviare NVDA.
- **Elenco delle applicazioni disattivate:** Nomi di eseguibili separati da virgole in cui i temi audio sono del tutto spenti; puoi anche scegliere quali categorie di suono silenziare lì.
- **Ricarica un suono del tema quando il file cambia:** Un suono sostituito o eliminato nella cartella del tema cambia o si ferma in un paio di secondi, senza riavviare NVDA.
- **Prepara i suoni del tema in background:** Decodifica i suoni subito dopo il caricamento del tema, su un thread dedicato, così il primo suono non attende il decodificatore.
- **Converti in WAV o FLAC i suoni che richiedono FFmpeg:** Riscrive nella cartella del tema i suoni che solo FFmpeg può decodificare, così dopo suonano senza FFmpeg. La conversione stessa richiede ancora FFmpeg.
- **Suoni di digitazione:** Suoni di macchina da scrivere o di tastiera meccanica: digitazione spaziale, mappatura intelligente, limitazione ai campi di modifica, scelta del pacchetto e volume. **Origine dei suoni di digitazione:** il pacchetto scelto (predefinito), i suoni del tema stesso, oppure prima i suoni del tema e poi il pacchetto. I pacchetti importati sono salvati in audio-themes-typing-sounds nella cartella di configurazione di NVDA e sopravvivono agli aggiornamenti.
- **Gestione della configurazione:** Cerca aggiornamenti, includi le versioni beta ed esporta o importa tutta la configurazione, temi, regole e suoni, in un unico file .atcfg.

### 2. Scheda Motore Audio
- **Normalizzazione intelligente del volume:** Regola dinamicamente i suoni deboli e forti a un livello costante.
- **Inviluppo fluido:** Applica micro dissolvenze in apertura e in chiusura per evitare crepitii o clic audio.
- **Panning 3D fluido:** Crea un effetto di scivolamento quando gli oggetti si spostano sullo schermo invece di saltare istantaneamente.
- **Caching in RAM:** Carica i suoni in memoria per una riproduzione a latenza zero.
- **Ritaglia silenzio:** Rimuove automaticamente gli spazi silenziosi all'inizio e alla fine dei file audio in base a una soglia personalizzabile.
- **Noise Gate:** Elimina il sibilo di sottofondo di basso livello dai temi audio registrati male. Include i cursori per Soglia, Attacco e Rilascio.
- **Potenziamento dei bassi (Bass Boost):** Migliora le basse frequenze per dare più corpo ai suoni. Include cursori per Guadagno e Frequenza di taglio.
- **Modalità di uscita audio:** Passa dall'audio spaziale 3D completo (Stereo) a quello centrato (Mono).
- **Audio spaziale della barra di avanzamento:** Scegli se le barre di avanzamento eseguono il panning da sinistra a destra in base alla loro percentuale di avanzamento o in base alla loro posizione fisica sullo schermo. Include anche un interruttore per alzare la tonalità all'aumentare dell'avanzamento.

#### 3. Scheda Riverbero
Simula l'acustica ambientale per far sembrare i suoni riprodotti in una stanza fisica.
- **Abilita riverbero:** Interruttore principale per gli effetti ambientali.
- **Dimensioni della stanza:** Regola la dimensione percepita della stanza virtuale.
- **Smorzamento (Damping):** Controlla la rapidità con cui le alte frequenze vengono assorbite (simulando pareti morbide rispetto a quelle dure).
- **Livello bagnato / Livello asciutto (Wet/Dry):** Bilancia la quantità di riverbero elaborato rispetto al suono pulito originale.
- **Ampiezza (Width):** Regola la diffusione stereo della coda del riverbero.

#### 4. Scheda Formati Audio
- **Usa FFmpeg:** Abilita il supporto per formati audio compressi come MP3, FLAC, M4A e OGG.
- **Stato FFmpeg:** Mostra se FFmpeg è installato. In caso contrario, viene fornito un pulsante per scaricarlo ed estrarlo automaticamente (~12 MB).
- **Converti i suoni del tema:** I tre controlli sotto FFmpeg. **Formato di destinazione** sceglie WAV, che suona ovunque, o FLAC, senza perdita e più piccolo. **Converti ora tutti i suoni del tema** riscrive ogni suono della cartella che richiede FFmpeg. Il testo sotto elenca i formati nativi (WAV, OGG, MP3 e FLAC) e quelli che richiedono FFmpeg (M4A, AAC, OPUS, WMA, MP2 e AC3).

#### 5. Scheda Earcons & Regole di Pronuncia
Un potente motore di regole per la pronuncia fonetica e i suoni di stato personalizzati.
- **Elenco delle regole:** Mostra tutte le regole attive filtrate per categoria (Ruolo, Stato, Testo, Carattere, ecc.).
- **Editor delle regole:** Quando aggiungi o modifichi una regola, puoi definire:
  - **Modello / Valore:** Il modello Regex, il ruolo o lo stato da far corrispondere.
  - **Tipo di azione:** Scegli di riprodurre un wave integrato, un file wav personalizzato, un segnale acustico, regolare la prosodia (tono/velocità), sostituire il testo o non fare nulla.
  - **Azione vocale:** Decidi se NVDA deve mantenere il testo originale, modificare il testo pronunciato o essere completamente silenziato quando la regola corrisponde.
  - **Regolazioni audio:** Cursore del volume, offset di ritaglio iniziale/finale (in millisecondi), tonalità/durata per i segnali acustici.
  - **Filtri:** Limita la regola ad applicazioni specifiche, titoli di finestre o URL di siti Web (è supportata l'espressione regolare Regex).
- **Operazioni batch:** Esporta/importa dizionari di regole, abilita/disabilita tutte le regole o testa le regole direttamente dall'interfaccia.

#### 6. Scheda Varie
Configurazione avanzata per i moduli di navigazione.
- **Navigazione per frasi (Alt+Frecce):** Regola il volume dei segnali acustici per i confini dei paragrafi, attiva gli annunci di formattazione, configura l'omissione dei riferimenti di Wikipedia, regola la ricostruzione della frase tra i paragrafi e definisci caratteri di punteggiatura personalizzati per la suddivisione di frasi/proposizioni.
- **Navigazione del testo (Alt+Maiusc+Frecce):** Regola il volume del crepitio e configura i comportamenti del segnale acustico di fine testo.
- **Navigazione web avanzata (BrowserNav):** Regola il volume del crepitio e dei segnali acustici durante la navigazione QuickSearch, e imposta il volume del segnale per saltare il disordine (Skip Clutter).
- **Livello di navigazione (NVDA+Win+N):** Configura i timeout di uscita automatica, i suoni delle azioni del livello, i tasti pass-through (ignora tasto) e attiva o disattiva modalità di navigazione specifiche.
- **Motore di navigazione del browser:** Come vengono attivati i suoni della modalità lettura. **Basato su eventi** (predefinito) suona quando avviene lo spostamento. **Timer di polling** è il modo precedente e controlla la posizione a intervalli.
- **Soppressione dello stesso elemento:** Per quanti millisecondi lo stesso elemento non riproduce il suo suono (0 disattiva), per le pagine che annunciano due volte lo stesso elemento.

#### 7. Scheda Ordine di Lettura
- **Formato di annuncio globale:** Cambia il modo in cui NVDA legge gli elementi a livello globale (es. Predefinito: Nome -> Ruolo -> Stato, o Stato -> Ruolo -> Nome).
- **Personalizzazione per ruolo:** Usa la casella di ricerca per trovare ruoli specifici (come Casella di controllo o Link) e assegna loro un formato di annuncio univoco.

#### 8. Scheda Profili App
- Cambia automaticamente le esperienze audio in base all'applicazione attiva.
- **Aggiungi profilo:** Inserisci l'eseguibile di un'applicazione (es. `chrome.exe`) e assegna uno specifico Tema Audio e/o un Pacchetto Suoni di Digitazione che si attiverà istantaneamente quando passi a quell'app.

#### 9. Scheda Ricerca Rapida e Segnalibri
- Gestisci regole di navigazione specifiche per dominio per la navigazione web.
- Assegna tasti (come J o K) per passare rapidamente a elementi specifici (QuickJump), saltare automaticamente i menu disordinati (SkipClutter) o eseguire script Python personalizzati su siti Web specifici.

#### 10. Scheda Primo/Ultimo Elemento
- **Abilita il rilevamento del primo/ultimo elemento:** Riproduce un suono di "urto" (bump) unico quando raggiungi l'inizio o la fine di un elenco, di un menu o di una visualizzazione ad albero.
- **Ambito di rilevamento:** Applica questo universalmente a tutti i ruoli o selettivamente a ruoli specifici (utilizzando il pulsante "Seleziona ruoli").
- **Comportamento per gli elementi singoli:** Decidi se gli elementi che sono gli unici presenti in un elenco devono essere trattati come il primo, l'ultimo o essere ignorati completamente.

#### 12. Scheda Appunti
- Configura gli annunci sonori degli appunti per le operazioni di copia, taglio e incollaggio del contenuto. Consente di selezionare suoni personalizzati e regolare il volume delle notifiche degli appunti.

#### 13. Scheda Emoji
- Configura il motore di miglioramento degli emoji. Consente di regolare la pronuncia, la sostituzione del testo e il comportamento dell'elaborazione degli emoji nell'intera interfaccia.

### Utilizzo di Audio Themes Studio V2

Audio Themes Studio consente di creare e modificare temi audio. Per aprire lo studio:

1. Apri il menu NVDA (NVDA+N).
2. Seleziona "Audio Themes Studio".

Nello studio puoi:

- **Creare un nuovo tema audio:** Questo ti guiderà attraverso il processo di creazione di un nuovo tema da zero.
- **Personalizzare un tema audio esistente:** Seleziona questa opzione per modificare i suoni di un tema installato.
- **Registrare dal microfono:** Ora puoi registrare nativamente la tua voce o qualsiasi suono direttamente dal tuo microfono per assegnarlo a un evento dell'interfaccia utente!
- **Trascina e rilascia (Drag & Drop):** Puoi trascinare e rilasciare file audio direttamente nella finestra di Studio per assegnarli rapidamente.
- **Store dei temi nel cloud:** Sfoglia, ascolta in anteprima e scarica i temi creati dalla community direttamente da Studio, senza bisogno di browser esterni.

### Esportazione del tuo Tema

Dopo aver creato o modificato un tema, puoi esportarlo come file `.atp` per condividerlo con altri. Troverai l'opzione di esportazione nella schermata di modifica.

## Regole avanzate e Punteggiatura fonetica

Le regole per Earcons e Speech consentono a NVDA di riprodurre earcons (icone acustiche) e altri effetti vocali, come i cambiamenti di prosodia.

### Utilizzo
1. Assicurati che il componente aggiuntivo sia abilitato. Premi NVDA+Alt+P per attivarlo/disattivarlo.
2. Le regole possono essere configurate tramite una finestra di dialogo nel menu delle preferenze di NVDA.
3. Per impostazione predefinita, avrai un set di regole audio predefinite.
4. Le regole vengono salvate in un file denominato `earconsAndSpeechRules.json` nella directory di configurazione utente di NVDA.

### Verbosità dello stato (State Verbosity)
Il componente aggiuntivo include una funzione che ti consente di silenziare e nascondere il parlato o i suoni per gli stati che potrebbero causare fastidio costante (ad esempio, gli stati "espanso" o "non selezionato").
Per utilizzare questa funzione:
1. Vai alle impostazioni delle Regole vocali e modifica lo stato che desideri silenziare.
2. Seleziona l'opzione denominata **"Sopprimi disordine di stato" (Suppress state clutter)**.
3. Ora puoi usare la scorciatoia rapida per cambiare il livello di verbosità ogni volta che lo desideri.
* Puoi attivare/disattivare questa opzione tramite la scorciatoia del livello **(NVDA+Maiusc+A poi s)** o tramite la scorciatoia diretta **(NVDA+Alt+[)**.
* Quando riduci la verbosità, qualsiasi stato per cui hai abilitato questa opzione verrà silenziato. Quando aumenti di nuovo la verbosità, il componente aggiuntivo tornerà a leggere normalmente tutti gli stati.

## Funzionalità avanzate e Segreti

In questo componente aggiuntivo sono integrate una serie di funzionalità altamente avanzate che potrebbero non essere evidenti a prima vista:

### 1. Livello di Navigazione
- **Scorciatoia:** `NVDA+Win+N`
- **Descrizione:** Una volta entrato in questo livello (layer), non hai più bisogno di tenere premuto `Alt`, `Maiusc` o qualsiasi tasto modificatore per navigare. Puoi usare solo i tasti freccia!
- **Come si usa:**
  - Usa le Frecce Sinistra/Destra per scorrere tra **27 diverse modalità di navigazione** (Carattere, Parola, Riga, Frase, Paragrafo, Intestazione, Link, Pulsante, Campo di modifica, Tabella, ecc.).
  - Usa le Frecce Su/Giù per saltare all'elemento precedente/successivo in base alla modalità corrente.
  - Premi `C` per copiare l'elemento corrente negli appunti.
  - Premi `S` per sillabare l'elemento corrente.
  - Premi `R` per leggere tutto partendo dall'elemento corrente.
  - Premi `Esc` per uscire dal livello.

  - **Uscita automatica:** Se il livello resta dieci secondi senza tasti, si chiude con un avviso sonoro.
  - **Passaggio dei tasti:** Un tasto che non appartiene al livello lo chiude e passa a Windows.
  - **Personalizzazione:** Nelle impostazioni, scheda «Varie», si attivano o disattivano i modi e si regolano suoni e tempo limite.

#### Tutti e 27 i modi di navigazione

I 27 modi sono divisi in due gruppi: **modi di testo** (si naviga per unità di lettura) e **modi per elementi web** (si salta a elementi HTML specifici). Con le frecce sinistra e destra si passa tra tutti i modi attivi.

**Modi di testo (si spostano con le frecce su e giù):**

1. **Carattere** — Spostarsi carattere per carattere (le frecce su e giù inviano le frecce sinistra e destra)
2. **Parola** — Spostarsi parola per parola
3. **Righe** — Spostarsi riga per riga
4. **Frase** — Spostarsi frase per frase
5. **Paragrafo** — Spostarsi paragrafo per paragrafo

**Modi per elementi web (le frecce su e giù inviano il tasto di navigazione rapida di NVDA):**

6. **Intestazioni** (`H`) — Saltare tra le intestazioni di ogni livello
7. **Link** (`K`) — Saltare tra i link
8. **Link non visitati** (`U`) — Saltare solo tra i link non visitati
9. **Link visitati** (`V`) — Saltare solo tra i link visitati
10. **Campi modulo** (`F`) — Saltare tra i campi modulo (input, select, textarea)
11. **Pulsanti** (`B`) — Saltare tra i pulsanti
12. **Campi di modifica** (`E`) — Saltare tra i campi di modifica
13. **Caselle di controllo** (`X`) — Saltare tra le caselle di controllo
14. **Caselle combinate** (`C`) — Saltare tra le caselle combinate e gli elenchi a discesa
15. **Pulsanti di opzione** (`R`) — Saltare tra i pulsanti di opzione
16. **Immagini** (`G`) — Saltare tra immagini e grafica
17. **Elenchi** (`L`) — Saltare tra gli elenchi HTML
18. **Elementi elenco** (`I`) — Saltare tra i singoli elementi elenco
19. **Tabelle** (`T`) — Saltare tra le tabelle HTML
20. **Frame** (`M`) — Saltare tra i frame e i frame incorporati (iframe)
21. **Articoli** (`A`) — Saltare tra gli articoli
22. **Punti di riferimento** (`D`) — Saltare tra i punti di riferimento ARIA
23. **Separatori** (`S`) — Saltare tra separatori e linee orizzontali
24. **Virgolette** (`Q`) — Saltare tra le citazioni in blocco
25. **Oggetti** (`O`) — Saltare tra gli oggetti incorporati (Flash, Java ecc.)
26. **Blocchi di testo** (`N`) — Saltare tra i blocchi di testo
27. **Ricerche** (`F3`) — Saltare tra i campi di ricerca e la ricerca nella pagina

> **Nota:** Quando è selezionato un modo per elementi web, le frecce su e giù inviano il tasto di navigazione rapida corrispondente (per esempio `H` per le intestazioni o `K` per i link) e NVDA salta all'elemento precedente o successivo corrispondente nella pagina. È come premere quegli stessi tasti nella modalità esplorazione di NVDA, ma senza bisogno di un tasto modificatore.


### 2. Sonar Audio
- **Scorciatoia:** `NVDA+Alt+R` (o `NVDA+Maiusc+A` poi `r`)
- **Descrizione:** Una funzione incredibile che analizza l'intera finestra attiva, raccoglie tutti i controlli al suo interno (pulsanti, elenchi, testi) e riproduce rapidamente i loro suoni associati da sinistra a destra nello spazio 3D. Questo ti dà una "immagine" sonora del layout della finestra e di quanto è popolata!

### 3. Segnale Audio (Beacon)
- **Scorciatoia:** `NVDA+Maiusc+B` (o `NVDA+Maiusc+A` poi `a`)
- **Descrizione:** Puoi "rilasciare" un segnale audio (beacon) nella posizione corrente dell'oggetto navigatore. Questo è utile per marcare un oggetto e seguirlo contestualmente durante un'analisi del Sonar Audio.

### 4. Livello di Comando Temi Audio
- **Scorciatoia:** `NVDA+Maiusc+A`
- **Descrizione:** Invece di memorizzare dozzine di scorciatoie, entra in questo livello e premi un solo tasto per eseguire un comando:
  - `t` : Attiva/disattiva i temi audio.
  - `p` : Attiva/disattiva regole vocali e Earcons.
  - `n` e `b` : Tema successivo/precedente.
  - `Freccia Su` e `Freccia Giù` : Aumenta/diminuisci il volume del tema.
  - `s` : Attiva/disattiva verbosità di stato.
  - `o` : Scorri rapidamente l'ordine di pronuncia (es. Nome poi Ruolo, o Ruolo poi Nome).
  - `c` : Pronuncia il livello di intestazione corrente.
  - `y` : Scorri i temi.
  - `i` : Scorri i suoni di digitazione.
  - `u` : Attiva/disattiva i suoni di digitazione.
  - `h` : Aiuto.

### 5. Segnalazione Oggetti 3D
- **Scorciatoia:** `NVDA+Tab`
- **Descrizione:** Riporta l'oggetto corrente sotto il cursore, ma mappa perfettamente le sue coordinate audio spaziali 3D in modo che tu possa sentire la sua esatta posizione fisica sullo schermo rispetto al centro.

### 6. Integrazione nel vassoio di sistema (System Tray)
- **Descrizione:** Il componente aggiuntivo inietta opzioni di accesso rapido direttamente nel menu della barra delle applicazioni di NVDA (System Tray). Puoi fare clic con il pulsante destro del mouse sull'icona di NVDA accanto all'orologio sulla barra delle applicazioni per accedere istantaneamente ad "Audio Themes Studio" o per attivare/disattivare i temi senza dover aprire la finestra di dialogo completa delle preferenze.

### 7. Suoni di Stato del Sistema (System Status Sounds)
- **Descrizione:** Riproduce segnali audio per eventi a livello di sistema come connessione/disconnessione di dispositivi USB, variazioni di alimentazione CA, stato della batteria, connettività di rete e sospensione/riattivazione del sistema. Tutti gli eventi sono monitorati tramite notifiche native di Windows (nessun polling).
- **Eventi:**
  - **Alimentazione CA collegata/scollegata:** Riproduce un suono quando colleghi o scolleghi il cavo di alimentazione del portatile.
  - **Batteria scarica/critica/carica:** Riproduce avvisi basati su soglie quando il livello della batteria scende sotto percentuali configurabili o quando è completamente carica.
  - **Dispositivo USB collegato/scollegato:** Rileva qualsiasi connessione o rimozione di un dispositivo USB (tastiere, mouse, chiavette USB, ecc.).
  - **Montaggio/Smontaggio volume di archiviazione:** Rileva l'assegnazione di lettere di unità per chiavette USB, dischi rigidi esterni e schede SD.
  - **Rete connessa/disconnessa:** Controlla lo stato della connettività a intervalli configurabili e riproduce un suono ai cambiamenti di stato.
  - **Riattivazione/sospensione del sistema:** Riproduce suoni quando il computer si riprende dalla modalità di sospensione o vi entra.
- **Suoni personalizzati:** Posiziona i file `.wav` nella cartella del tuo tema con questi nomi:
  `sys_ac_plug.wav`, `sys_ac_unplug.wav`, `sys_battery_low.wav`, `sys_battery_critical.wav`, `sys_battery_full.wav`, `sys_usb_plug.wav`, `sys_usb_unplug.wav`, `sys_volume_plug.wav`, `sys_volume_unplug.wav`, `sys_network_connect.wav`, `sys_network_disconnect.wav`, `sys_wake.wav`, `sys_sleep.wav`
- **Configurazione:** Apri Impostazioni NVDA -> Temi Audio Avanzati -> scheda "Stato del Sistema" per abilitare/disabilitare i singoli eventi, regolare il volume e impostare le soglie della batteria.

## Scorciatoie da tastiera

| Tasto | Azione |
| --- | ------ |
| **NVDA+Alt+N** | Attiva/disattiva i temi audio. Premi due volte in rapida successione per attivare/disattivare i suoni di digitazione. |
| **NVDA+Alt+T** | Scorri i temi audio disponibili. |
| **NVDA+Alt+Y** | Scorri i pacchetti di suoni di digitazione disponibili. |
| **NVDA+Alt+K** | Attiva/disattiva i suoni di digitazione. |
| **NVDA+Alt+R** | Sonar audio: analizza la finestra attiva per creare una mappa audio dei suoi elementi. |
| **NVDA+Maiusc+B** | Rilascia/rimuove un segnale audio in corrispondenza dell'oggetto navigatore corrente. |
| **NVDA+Maiusc+A** | Accedi al livello dei comandi dei temi audio (premi questo, poi: h per aiuto, t per alternare, p per regole, n/b per tema successivo/precedente, frecce su/giù per il volume, y/i/u per scorrere/alternare temi/digitazione, a/r per segnale/sonar, s per verbosità, c per intestazione, o per ordine di lettura). |
| **NVDA+Alt+P** | Attiva/disattiva il componente aggiuntivo earcons e regole vocali. |
| **NVDA+Alt+[** | Attiva o disattiva la modalità concisa di segnalazione dello stato (verbosità dello stato). |
| **NVDA+H** | Pronuncia il livello di intestazione corrente. |
| **NVDA+Tab** | Riporta l'oggetto sotto il cursore con coordinate audio 3D complete. |
| **NVDA+Alt+S** | Pronuncia la frase corrente (SentenceNav). |
| **Alt+Frecce** | Navigazione avanzata per frasi. |
| **Alt+Win+Frecce** | Navigazione avanzata per proposizioni. |
| **Alt+Maiusc+Frecce** | Navigazione avanzata per paragrafi. |
| **NVDA+Alt+Frecce** | Navigazione web avanzata (BrowserNav). |
| **Ctrl+Alt+J** | QuickSpeak: lettura rapida secondo il segnalibro QuickSpeak di BrowserNav (solo in modalità lettura). |
| **NVDA+Win+N** | Attiva il livello di navigazione (navigazione veloce senza modificatori). |
| **Ctrl+C / X / V** | Copia, Taglia e Incolla con annunci audio. |
| **Ctrl+A** | Seleziona Tutto con annuncio audio. |
| **Ctrl+Z / Y** | Annulla e Ripeti con annunci audio. |
| **Ctrl+Shift+V** | Incolla testo non formattato con annuncio audio. |
| **Ctrl+Shift+Z** | Ripeti alternativo con annuncio audio. |

## Compatibility & Requirements
- **NVDA Version:** Requires NVDA 2026.1.0 or later.
- **Last Tested NVDA Version:** 2027.1.0
- **Operating System:** Windows 10 or Windows 11.

## Source Code & Repository
You can view the source code, report issues, or contribute to the project on GitHub:
[Advanced Audio Themes Repository](https://github.com/HassanAlBarshoumy/advanced_audio_themes)

## Change Log

### Version 10.0 - 10.22

- **Versione 10.22–10.15:** Il componente aggiuntivo non inghiotte più un tasto e non si blocca più dentro l'hook della tastiera: passa il verdetto di NVDA, e il secondo Tab di una finestra di dialogo arriva di nuovo. La patch che recupera il gestore dei gesti di NVDA è sistemata insieme.
- **Versione 10.14:** Un aggiornamento non cancella più il tuo lavoro: l'attività di disinstallazione che girava a ogni aggiornamento eliminava l'intera cartella dei temi audio, e con essa i temi creati o scaricati e i pacchetti importati. Temi, pacchetti sonori e impostazioni ora restano dove sono.
- **Versione 10.13:** La scheda «Generale» delle impostazioni si apre di nuovo. La guida e la pagina conservavano il valore restituito da addonHandler.initTranslation(), cioè None, invece della funzione che installa, quindi ogni richiesta di testo sollevava TypeError.
- **Versione 10.12:** La guida di configurazione sta in uno schermo piccolo o con il testo molto ingrandito: le parole di un passo scorrono e i pulsanti restano sotto, così «Fine» è sempre raggiungibile.
- **Versione 10.11:** Il download torna più leggero: il pacchetto non contiene più gli script di strumenti del repository, e il componente installato non cambia.
- **Versione 10.10:** La guida di configurazione legge ogni passo dopo che il focus si è spostato, così il benvenuto e il riepilogo non vengono più tagliati dopo la prima riga, e un salvataggio fallito ti lascia sul riepilogo invece che in mezzo alle domande.
- **Versione 10.9:** Una versione pubblicata non viene mai ricostruita, così il checksum che lo store dei componenti verifica corrisponde sempre al file pubblicato.
- **Versione 10.8:** Il controllo della cartella che ricarica un tema quando cambiano i suoi suoni ora nota anche su Windows un suono aggiunto o rimosso.
- **Versione 10.7:** Una nuova guida di configurazione percorre gli otto controlli della scheda «Generale» una domanda alla volta, con parole tue: ogni risposta si applica subito e senti il suono che produce, basta la tastiera, Escape rimette ogni impostazione al suo posto e un riepilogo finale dice cosa è stato impostato.
- **Versione 10.3:** Disattivare o ricaricare il componente non lascia più NVDA con tastiera o voce che non rispondono: ogni patch viene ritirata per conto suo, e una patch che non si riesce a ripristinare viene segnalata.
- **Versione 10.2:** «Riproduci un suono per ogni ruolo all'interno di documenti e pagine web» ora funziona sia con il motore Earcons e regole vocali acceso sia spento, e una modifica ha effetto sull'elemento successivo senza riavviare NVDA.
- **Versione 10.1:** La conversione audio è fedele bit per bit: un file FLAC che superava 1,0 viene riscritto nel range valido, e la perdita di un passo su ogni file convertito è sparita.
- **Versione 10.0:** Il motore audio è compilato dal codice di Steam Audio con le sole funzioni usate da questo componente: phonon.dll scende da 50,50 MiB a 5,56 MiB e il suono resta identico.

### Versione 9.49

- **Versione 9.49:** Sicurezza e stabilità: il download di FFmpeg controlla l'archivio prima di estrarlo, disattivare il componente annulla tutto il lavoro programmato, i suoni di temi, appunti, digitazione e stato del sistema creano da soli il proprio lettore, e con la punteggiatura fonetica attiva un passaggio di voce non solleva più un errore.

### Versione 9.48

- **Versione 9.48:** Installazione riparata: ogni installazione e ogni aggiornamento falliva perché l'installer controllava una proprietà che NVDA non fornisce ai componenti (`isPendingRemove`). La migrazione dei temi durante l'installazione è protetta, e l'avviso sui componenti in conflitto con il pulsante «Rimuovi selezionati» funziona di nuovo.

### Versione 9.46

- **Versione 9.46:** Pulizia: corretti un modello obsoleto nella punteggiatura fonetica e un confronto di versioni che leggeva `9.46-beta` come la più vecchia; rimossi oltre cinquanta importazioni, variabili e rami mai eseguiti, e i valori predefiniti inclusi corrispondono alla specifica.

### Versione 9.45

- **Versione 9.45:** Errori d'uso corretti: l'importazione di cartelle nello Studio, l'attivazione dal menu o dalla tray e l'apertura e il salvataggio delle impostazioni, che riportava cinque impostazioni ai valori predefiniti senza dirlo. Il pacchetto è il 51,7 % più piccolo e il sonar 3D non occupa più il thread del suono.

### Versione 9.44

- **Versione 9.44:** Suono e importazione: i suoni dei temi e della digitazione si decodificano in modo nativo a qualsiasi frequenza e profondità di bit, è supportato FLAC, il riverbero non perde più la posizione stereo, i suoni di navigazione rapida corrispondono all'elemento su cui si atterra, i suoni suonano durante «Leggi tutto», e le importazioni sono protette da percorsi malevoli e bombe zip.

### Versione 9.40

- **Versione 9.40:** Avvio e velocità: corretto un gestore di eventi che poteva registrarsi più di una volta per sessione, e stato del sistema, voce e suoni leggono le impostazioni dalla cache invece di toccare il file a ogni evento.

### Versione 9.39

- **Versione 9.39:** Livello comandi e arresti anomali: F1 apre la guida nella lingua dell'utente, H elenca tutti i comandi del livello, corretti tre errori nelle raccolte di regole e un descrittore di file lasciato aperto con le onde fonetiche, e la digitazione suona più rapida.

### Versione 9.38

- **Versione 9.38:** Convivenza: risolto il conflitto con NVDAExtensionGlobalPlugin, la regola RIGA VUOTA funziona anche con la navigazione a frecce, la freccia su nella modalità frase si muove di nuovo, ed Emoji e Appunti hanno scorciatoie proprie (NVDA+Alt+E e NVDA+Alt+C).

### Versione 9.34

- **Versione 9.34:** Scorciatoie: aprendo e chiudendo i gesti di immissione si perdevano tutte le scorciatoie assegnate dall'utente; ora no. Il livello di navigazione ha in questo manuale la tabella di tutti i tasti e l'elenco dei 27 modi.

### Version 9.33
- **Motore Emoji:** Nuovo motore di elaborazione emoji per migliorare la pronuncia e la gestione degli emoji.
- **Annunci Appunti:** Segnali audio durante le operazioni di copia, taglio e incollaggio.
- **Nuovo Tema:** Tema audio futuristico HAS Future Sound incluso di serie.
- **Correzione ZIP:** Risolto un problema con l'importazione dei temi in formato ZIP.
- **Rafforzamento stato sistema:** Migliorata la stabilità dei suoni di stato del sistema.
- **Prestazioni:** Miglioramenti generali delle prestazioni e ottimizzazione del motore audio.
- **Gesti di input:** Nuovi gesti di input e miglioramenti nell'assegnazione delle scorciatoie da tastiera.

### Version 9.32
- **Suoni di stato del sistema:** Added a completely new module to monitor and play sounds for system-level events (USB plug/unplug, AC power changes, battery status, network connectivity, and system wake/sleep) using native Windows notifications for zero lag.
- **Audio DSP Enhancements:** Completely rewrote the Bass Boost (Low-shelf filter) and Noise Gate algorithms to support correct attack/release times and improved sound quality. Added a full UI in the settings panel to control these DSP effects.
- **3D Spatial Audio Fixes:** Resolved an issue causing lag in 3D audio playback for progress bars.

### Version 9.30 - 9.31
- **Universal First/Last Item Detection:** Added support for first/last item detection for *all* NVDA roles, instead of just lists and menus.
- **Advanced Detection Modes:** Introduced 3 detection modes (smart, strict, any_sibling) with multi-hop traversal to guarantee accurate detection of the first and last elements even in complex web layouts.

### Version 9.27 - 9.28
- **Role vs State Sounds Priority:** Fixed an issue where state sounds (like "checked") were wrongly suppressing role sounds (like "checkbox").
- **Fallback Behaviors:** Added custom fallback settings for first/last item sounds, allowing users to select custom sounds or bypass missing roles.
- **Heading Support:** Added support for Heading levels 7, 8, and 9.

### Version 9.23 - 9.26
- **Sentence Navigation Fixes:** Fixed a bug causing NVDA to endlessly repeat sentences when reading Arabic text in VirtualBuffers.
- **NVDA 2026.2 Compatibility:** Migrated to the new `NVDAHelper.localLib.generateBeep` API to resolve deprecation warnings and ensure stability on future NVDA versions.
- **Auto-Update Fix:** Resolved a critical freeze in NVDA during the auto-update download process.

### Versione 9.21 - 9.22
- **Miglioramenti dell'Importazione:** Aggiunto il supporto per l'importazione di cartelle non compresse come temi e una finestra di dialogo per scegliere tra l'importazione di una cartella o di un file ZIP/.atp.
- **Aggiornamento automatico e Pre-rilascio:** Aggiunte caselle di controllo nella scheda Generale per gestire gli aggiornamenti automatici e optare per le build beta pre-rilascio.

### Versione 9.20
- **Ottimizzazione dell'interfaccia utente delle Impostazioni:** Importanti miglioramenti delle prestazioni nella finestra di dialogo delle Impostazioni. Sostituite le griglie lente con ListCtrl veloci e implementato il caricamento lento per le schede pesanti.
- **Caching dei Temi:** Caching dei temi installati per ridurre le operazioni di I/O dei file all'avvio.

### Versione 9.11 - 9.13
- **Rilevamento dei Conflitti:** Aggiunta una finestra di dialogo intelligente all'avvio che rileva i componenti aggiuntivi NVDA in conflitto (come i vecchi plugin dei temi audio) e consente all'utente di disabilitarli o disinstallarli in modo sicuro.

### Versione 9.4 - 9.10
- **Decodifica MP3 Nativa:** Integrato libmpg123 per una decodifica MP3 rapida e nativa senza fare affidamento interamente su FFmpeg.
- **Pipeline di Elaborazione Audio:** Aggiunto il caching RAM per OGG, il supporto per file WAV a 24 bit e migrazione completa delle funzionalità DSP audio (SmartVolume, Envelope, TrimSilence) nella nuova pipeline.
- **Traduzioni:** Completata al 100% la localizzazione in arabo, spagnolo, italiano, russo, tedesco e cinese.

## Traduttori
- **Spagnolo:** Hassan AlBarshoumy, Luis Carlos González Morales
- **Italiano:** Christian Cantelmi, Ciro Cantelmi
- **Russo:** Valentin Kupriyanov
- **Cinese:** Cary-rowen, Jerry
- **Tedesco:** René L

