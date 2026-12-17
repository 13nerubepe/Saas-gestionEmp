# Sprint 5 — Des agents fiables, qui aident à prospecter

## Sprint Goal

« Le fondateur sait quand il peut se fier à l'agent juridique, et l'IA lui
rédige le message de chaque suivi du jour, qu'il envoie après l'avoir validé. »

## Pourquoi ces US (refinement)

Les deux éléments les mieux classés au backlog ne peuvent pas entrer :

| Élément | Raison |
|---|---|
| Mise en ligne et IA réelle (2 pts) | Toujours bloquée : pas d'accès au serveur ni de clé Gemini. Impediment porté par le Scrum Master. |
| US-10 Calendrier des obligations (5 pts) | Toujours pas Ready : la liste officielle des obligations n'a pas été fournie. |

Le sprint prend donc la colonne « sinon » de la revue du sprint 4, réordonnée
par valeur après une remarque du refinement : la relance d'impayé s'ouvre déjà
dans WhatsApp ou dans la messagerie du fondateur. Ce qui manque le plus au
quotidien, c'est le message de prospection et de suivi (retour du professeur :
prospecter, relancer, fidéliser).

## Valeur ajoutée du sprint

| Avant | Après |
|---|---|
| L'agent juridique répond sans dire s'il est sûr de lui | Chaque réponse affiche sa fiabilité, calculée par le code |
| Sur une question fragile, le fondateur décide seul | Il est orienté vers un avocat, avec un dossier prêt à lui transmettre |
| L'IA ne rédige que les relances d'impayés | Elle rédige aussi le message de chaque suivi : relance d'un prospect, prise de nouvelles, rendez-vous |
| Un message préparé dans l'application part à la main, sans trace | Le fondateur valide l'email, l'application l'envoie et l'inscrit dans l'historique du client et au journal |

## Sprint Backlog

Capacité : vélocité 12-13 points. Engagement : **12 points**.

| Rang | Élément | Valeur | Pts | Statut |
|---|---|---|---|---|
| 1 | US-16 + US-20 Fiabilité et orientation, agent juridique | 4 | 4 | ✅ Done (PR #10) |
| 2 | US-08 Messages de suivi et de prospection rédigés par l'IA | 4 | 3 | ✅ Done (PR #11) |
| 3 | US-07 Validation des actions et envoi des emails après validation | 4 | 5 | ✅ Done (PR #12) |

## User Stories et critères d'acceptation

### US-16 + US-20 Fiabilité et orientation de l'agent juridique (4 pts)

> En tant que **fondateur**, je veux connaître le niveau de confiance de chaque
> réponse de l'agent juridique, et être orienté vers un avocat quand il atteint
> ses limites, afin de ne pas décider sur une réponse fragile.

1. **Étant donné** une question juridique, **alors** la réponse affiche une
   fiabilité : élevée, moyenne ou faible.
2. La fiabilité est **plafonnée par le code**, jamais laissée au seul modèle :
   - sans texte cité, elle est faible ;
   - si le texte cité le plus proche est loin de la question (distance au-delà
     de `LEGAL_HIGH_CONFIDENCE_MAX_DISTANCE`), elle est au plus moyenne.
3. **Quand** la fiabilité est faible, **alors** la réponse oriente vers un
   avocat ou un conseil juridique, avec un bouton qui copie un dossier prêt à
   transmettre (question, réponse, articles cités, date).
4. Les réponses enregistrées avant ce sprint s'affichent sans fiabilité, sans
   erreur. Exception décidée en revue : celles qui n'avaient trouvé aucun texte
   sont marquées « faible » avec l'orientation, car elles ne citaient rien.
5. La fiabilité et l'orientation sont visibles sur la page de l'assistant et
   dans la carte du tableau de bord, en français et en anglais côté API.

### US-08 Messages de suivi et de prospection (3 pts restants)

> En tant que **fondateur**, je veux qu'un agent rédige mes messages aux
> clients, afin de relancer et prospecter plus vite.

1. **Étant donné** un suivi à faire (US-05), **quand** je clique « Rédiger le
   message », **alors** l'IA propose un message WhatsApp ou un email, adapté au
   motif du suivi et à l'historique du client.
2. Le message n'utilise que des faits calculés par l'application (nom,
   dernier échange, factures) : aucun chiffre ni aucune promesse inventée.
3. Le ton est au choix (cordial, direct). Le fondateur peut modifier le texte
   avant de l'envoyer.
4. WhatsApp s'ouvre avec le message prêt ; l'agent n'envoie rien de lui-même.
5. Chaque brouillon est enregistré (journal du conseiller), avec les faits
   utilisés, le modèle et la version du prompt.

### US-07 Validation des actions et envoi après validation (5 pts)

> En tant que **fondateur**, je veux valider ou rejeter chaque action qu'un
> agent propose, afin que rien ne parte sans mon accord.

1. Un email préparé par l'IA (relance d'impayé ou message de suivi) devient une
   **action proposée**, en attente.
2. **Quand** je valide (en modifiant le texte si je veux), **alors**
   l'application envoie l'email au client et l'inscrit dans l'historique du
   client. **Quand** je rejette, rien ne part.
3. Une action suit strictement : en attente → validée / rejetée → exécutée.
   Une action rejetée ou exécutée ne change plus (409).
4. Chaque étape écrit une ligne au **journal**, qui ne peut être ni modifié ni
   effacé.
5. Les actions en attente apparaissent dans « Ma journée » et sur une page
   « Actions à valider », réservée au fondateur.
6. Si l'envoi échoue, l'action reste validée avec l'erreur, et le fondateur
   peut réessayer.

## Definition of Done

Celle du sprint 4 : critères vérifiés, règles métier testées (isolation et
permissions comprises), specs frontend en CI, une PR par US relue et CI verte,
migrations propres, aucun secret. Textes de l'interface en français (dette i18n
acceptée jusqu'au sprint 6). La mise en ligne reste bloquée.

## Bilan du sprint

**12 points livrés sur 12 engagés.** Sprint Goal atteint : le fondateur voit la
fiabilité de chaque réponse juridique, l'IA rédige le message de chaque suivi,
et un email ne part qu'après sa validation.

| US | Ce qui a été livré | Vérification |
|---|---|---|
| US-16 + US-20 | Fiabilité calculée par le code (aucune citation valide : faible ; passage trop lointain : au plus moyenne), orientation vers un avocat et bouton « Copier le dossier pour mon avocat » | Tests services et API, spec du dossier, navigateur |
| US-08 | « Rédiger le message » sur chaque suivi (Ma journée, fiche client), faits calculés par l'application, ton cordial ou direct, WhatsApp ou email, brouillon enregistré | Tests des faits, du prompt et des permissions, navigateur |
| US-07 | Action proposée en attente, validation (texte modifiable) puis envoi, rejet sans envoi, états stricts (409), journal non modifiable, relance d'un envoi en échec, page « Actions à valider » et bandeau dans Ma journée, email ajouté à l'historique du client | Tests de la machine à états et du journal, navigateur (un seul email parti, celui validé) |

**Relecture.** Chaque PR a été relue avant le merge. Points corrigés :
- requêtes annulées dans le dialogue de message, pour qu'un brouillon d'un
  client ne s'affiche pas chez un autre ;
- signal d'exécution déclenché après le commit, pour éviter un double envoi si
  l'historique client échoue ;
- objet d'email sur une seule ligne ;
- ville saisie par l'utilisateur citée entre « ».

**Recette QA (17 décembre).** GO.
- Backend : ruff, migrations et 217 tests OK. Frontend : 20 specs OK.
- Parcours de bout en bout dans le navigateur, sur un nouveau compte fondateur.
  US-16/20 : fiabilité faible, orientation et dossier copié. US-08 : lien
  WhatsApp avec le numéro, depuis Ma journée et la fiche client. US-07 :
  exactement un email envoyé (Reply-To = fondateur), aucun après un rejet,
  email inscrit dans l'historique du client, 403 pour un employé.
- Non-régression : factures, trésorerie, conseiller et clients s'affichent.
- Aucun bug trouvé.

**Décisions prises en revue.**
- Les anciennes réponses juridiques sans texte trouvé sont marquées « faible ».
- Le journal est protégé par l'ORM. Un trigger PostgreSQL viendra si un audit
  le demande.

**Dette et risques.**
- Les prompts `legal-v2` et `follow-up-v1` n'ont tourné qu'avec le faux modèle.
- La production n'a pas de compte SMTP : les emails validés sont seulement
  écrits dans les journaux.
- Le dossier pour l'avocat est en français seulement (dette i18n).
- La police externe (`fonts.cdnfonts.com`) donne des erreurs de console quand
  le réseau la bloque : à héberger avec l'application.

**Impediments toujours ouverts.** Accès au serveur et clé Gemini (mise en
ligne), liste officielle des obligations (US-10), compte SMTP.


## Démonstration au jury

Support de la revue : `sprint-05-revue.pptx` (vision, backlog, sprint, US,
démonstration, rétrospective, proposition de sprint 6).

Avec le compte de démo (`python manage.py seed_demo`, données fictives). Sans
clé Gemini, les brouillons viennent du modèle de test : le texte est retouché à
l'écran, comme le fondateur peut le faire. La question fiscale de l'étape 1
n'appelle pas le modèle (aucun texte pertinent), elle montre donc le vrai
comportement.

1. Assistant juridique : « Quel est le taux de l'impôt sur les sociétés pour
   une SARL à Douala ? » → fiabilité faible, orientation, dossier copié.
2. Ma journée : suivi en retard de l'Hôtel Akwa Palace.
3. « Rédiger le message » → brouillon WhatsApp.
4. Canal email, « Préparer l'envoi » → action en attente.
5. « Valider et envoyer » → un seul email, ajouté à l'historique du client.
6. Un second email (Restaurant Le Wouri) rejeté depuis « Actions à valider ».
