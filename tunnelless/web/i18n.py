"""GUI languages and themes.

Every text of the GUI is written in English and goes through t(text): the English text is
the key of the table below, and a missing entry falls back to English. Texts with values
use str.format placeholders ({n}, {name}...), which stay the same in every language.

The language and the theme are saved per browser in two cookies (set by /prefs, app.py)
and read once when a page is built (set_client_prefs). Every NiceGUI client keeps its own,
so two people with different languages can use the GUI at the same time.

To add a language: add it to LANGS and one more column to every entry of _T.
"""
from __future__ import annotations

COOKIE_LANG = "tunnelless_lang"
COOKIE_THEME = "tunnelless_theme"
DEFAULT_LANG, DEFAULT_THEME = "en", "dark"

LANGS = {
    "en": {"name": "English", "short": "EN"},
    "es": {"name": "Español", "short": "ES"},
    "fr": {"name": "Français", "short": "FR"},
    "de": {"name": "Deutsch", "short": "DE"},
    "pt": {"name": "Português", "short": "PT"},
}
_COL = {"es": 0, "fr": 1, "de": 2, "pt": 3}

# Colors of each theme. The accent (wine red) is the same; acct is the accent used for text
# and lines, darker on the light theme so it keeps contrast on white.
THEMES = {
    "dark": {"bg": "#111113", "panel": "#17171a", "hover": "#1e1e22", "line": "#2a2a2f", "line2": "#26262a",
             "mute": "#8e8e96", "text": "#e6e6e9", "stage": "#0c0c0e", "acct": "#d4697a",
             "btn_on": "white", "btn_off": "grey-6"},
    "light": {"bg": "#f4f4f5", "panel": "#ffffff", "hover": "#ececef", "line": "#d8d8de", "line2": "#e6e6ea",
              "mute": "#6b6b74", "text": "#1b1b1f", "stage": "#e8e8ec", "acct": "#9b1f35",
              "btn_on": "grey-10", "btn_off": "grey-7"},
}

# English: (Español, Français, Deutsch, Português)
_T: dict[str, tuple[str, str, str, str]] = {
    # ---- frame, login, preferences
    "New run": ("Nueva run", "Nouveau calcul", "Neue Simulation", "Nova simulação"),
    "Runs": ("Runs", "Calculs", "Simulationen", "Simulações"),
    "Settings": ("Ajustes", "Paramètres", "Einstellungen", "Definições"),
    "Light theme": ("Tema claro", "Thème clair", "Helles Design", "Tema claro"),
    "Dark theme": ("Tema oscuro", "Thème sombre", "Dunkles Design", "Tema escuro"),
    "idle": ("libre", "libre", "frei", "livre"),
    "stopped": ("parado", "arrêté", "gestoppt", "parado"),
    "{n} queued": ("{n} en cola", "{n} en file", "{n} in Warteschlange", "{n} em fila"),
    "User": ("Usuario", "Utilisateur", "Benutzer", "Utilizador"),
    "Password": ("Contraseña", "Mot de passe", "Passwort", "Palavra-passe"),
    "Log in": ("Entrar", "Se connecter", "Anmelden", "Entrar"),
    "Too many attempts. Wait {n} min.": ("Demasiados intentos. Espera {n} min.",
                                         "Trop de tentatives. Attendez {n} min.",
                                         "Zu viele Versuche. Warte {n} min.",
                                         "Demasiadas tentativas. Aguarde {n} min."),
    "Wrong user or password.": ("Usuario o contraseña incorrectos.", "Utilisateur ou mot de passe incorrect.",
                                "Benutzer oder Passwort falsch.", "Utilizador ou palavra-passe incorretos."),
    # ---- run states and stages
    "finished": ("terminado", "terminé", "fertig", "concluído"),
    "queued": ("en cola", "en file", "in Warteschlange", "em fila"),
    "cancelled": ("cancelado", "annulé", "abgebrochen", "cancelado"),
    "running": ("en marcha", "en cours", "läuft", "em curso"),
    "error": ("error", "erreur", "Fehler", "erro"),
    "deleted": ("eliminadas", "supprimés", "gelöscht", "eliminadas"),
    "error in {stage}": ("error en {stage}", "erreur en {stage}", "Fehler in {stage}", "erro em {stage}"),
    "start": ("inicio", "démarrage", "Start", "início"),
    "plan": ("plan", "plan", "Plan", "plano"),
    "geometry": ("geometría", "géométrie", "Geometrie", "geometria"),
    "mesh": ("malla", "maillage", "Netz", "malha"),
    "solve": ("cálculo", "calcul", "Lösung", "cálculo"),
    "results": ("resultados", "résultats", "Ergebnisse", "resultados"),
    "post": ("post", "post", "Post", "pós"),
    # ---- runs list
    "Filter": ("Filtrar", "Filtrer", "Filtern", "Filtrar"),
    "All": ("Todas", "Toutes", "Alle", "Todas"),
    "Run": ("Run", "Calcul", "Simulation", "Simulação"),
    "Project": ("Proyecto", "Projet", "Projekt", "Projeto"),
    "Geometry": ("Geometría", "Géométrie", "Geometrie", "Geometria"),
    "Note": ("Nota", "Note", "Notiz", "Nota"),
    "Status": ("Estado", "État", "Status", "Estado"),
    "Front bal.": ("Balance del.", "Équil. AV", "Balance vorne", "Equil. diant."),
    "Date": ("Fecha", "Date", "Datum", "Data"),
    "Run not found": ("Run no encontrada", "Calcul introuvable", "Simulation nicht gefunden",
                      "Simulação não encontrada"),
    # ---- settings
    "Saving…": ("Guardando…", "Enregistrement…", "Speichern…", "A guardar…"),
    "Save": ("Guardar", "Enregistrer", "Speichern", "Guardar"),
    "no changes": ("sin cambios", "aucun changement", "keine Änderungen", "sem alterações"),
    "saved (no git repo)": ("guardado (sin repo git)", "enregistré (pas de dépôt git)",
                            "gespeichert (kein Git-Repo)", "guardado (sem repositório git)"),
    "saved; git commit failed (see logs)": ("guardado; git commit falló (ver logs)",
                                            "enregistré ; git commit a échoué (voir les logs)",
                                            "gespeichert; git commit fehlgeschlagen (siehe Logs)",
                                            "guardado; git commit falhou (ver logs)"),
    "saved and committed locally; git push failed (see logs)": (
        "guardado y commit local; git push falló (ver logs)",
        "enregistré et commit local ; git push a échoué (voir les logs)",
        "gespeichert und lokal committet; git push fehlgeschlagen (siehe Logs)",
        "guardado e commit local; git push falhou (ver logs)"),
    "saved and pushed to the repo": ("guardado y subido al repo", "enregistré et envoyé au dépôt",
                                     "gespeichert und ins Repo hochgeladen", "guardado e enviado para o repositório"),
    "saved; git not available": ("guardado; git no disponible", "enregistré ; git indisponible",
                                 "gespeichert; Git nicht verfügbar", "guardado; git indisponível"),
    # ---- run page
    "Reference": ("Referencia", "Référence", "Referenz", "Referência"),
    "Clone": ("Clonar", "Cloner", "Klonen", "Clonar"),
    "Download": ("Descargar", "Télécharger", "Herunterladen", "Descarregar"),
    "Requeue": ("Reencolar", "Remettre en file", "Erneut einreihen", "Repor na fila"),
    "Cancel run": ("Cancelar run", "Annuler le calcul", "Simulation abbrechen", "Cancelar simulação"),
    "Delete": ("Eliminar", "Supprimer", "Löschen", "Eliminar"),
    "Restore": ("Restaurar", "Restaurer", "Wiederherstellen", "Restaurar"),
    "Monitor": ("Monitor", "Suivi", "Monitor", "Monitor"),
    "Results": ("Resultados", "Résultats", "Ergebnisse", "Resultados"),
    "Case": ("Caso", "Cas", "Fall", "Caso"),
    "Back": ("Volver", "Retour", "Zurück", "Voltar"),
    "Delete the run from the GUI? The folder is kept on disk.": (
        "¿Eliminar la run de la GUI? La carpeta se conserva en el disco.",
        "Supprimer le calcul de l'interface ? Le dossier est conservé sur le disque.",
        "Simulation aus der GUI löschen? Der Ordner bleibt auf der Festplatte.",
        "Eliminar a simulação da GUI? A pasta é mantida no disco."),
    "Cancel the run? If it is running, Fluent is closed.": (
        "¿Cancelar la run? Si está en marcha se cierra Fluent.",
        "Annuler le calcul ? S'il est en cours, Fluent est fermé.",
        "Simulation abbrechen? Läuft sie, wird Fluent geschlossen.",
        "Cancelar a simulação? Se estiver em curso, o Fluent é fechado."),
    "Residuals": ("Residuos", "Résidus", "Residuen", "Resíduos"),
    "CL and CD": ("CL y CD", "CL et CD", "CL und CD", "CL e CD"),
    "Lift and drag (N)": ("Lift y drag (N)", "Portance et traînée (N)", "Auftrieb und Widerstand (N)",
                          "Sustentação e arrasto (N)"),
    "Front balance (%)": ("Balance del. (%)", "Équilibre AV (%)", "Balance vorne (%)", "Equilíbrio dianteiro (%)"),
    "Mean y+": ("y+ media", "y+ moyen", "Mittleres y+", "y+ médio"),
    "vs reference": ("vs referencia", "vs référence", "vs. Referenz", "vs referência"),
    "Forces per zone (half car)": ("Fuerzas por zona (medio coche)", "Efforts par zone (demi-voiture)",
                                   "Kräfte pro Zone (halbes Fahrzeug)", "Forças por zona (meio carro)"),
    "Zone": ("Zona", "Zone", "Zone", "Zona"),
    "% load": ("% carga", "% appui", "% Abtrieb", "% carga"),
    "zones": ("zonas", "zones", "Zonen", "zonas"),
    "ΔFz per zone relative to the reference (N)": ("ΔFz por zona respecto a la referencia (N)",
                                                   "ΔFz par zone par rapport à la référence (N)",
                                                   "ΔFz pro Zone gegenüber der Referenz (N)",
                                                   "ΔFz por zona em relação à referência (N)"),
    "Images": ("Imágenes", "Images", "Bilder", "Imagens"),
    "No images": ("Sin imágenes", "Aucune image", "Keine Bilder", "Sem imagens"),
    "Mosaic": ("Mosaico", "Mosaïque", "Mosaik", "Mosaico"),
    "Gallery": ("Galería", "Galerie", "Galerie", "Galeria"),
    "Side by side with the reference": ("Lado a lado con la referencia", "Côte à côte avec la référence",
                                        "Neben der Referenz", "Lado a lado com a referência"),
    # ---- new run: steps and status
    "Geometry and names": ("Geometría y nombres", "Géométrie et noms", "Geometrie und Namen", "Geometria e nomes"),
    "Case: mesh and solver": ("Caso: malla y solver", "Cas : maillage et solveur", "Fall: Netz und Solver",
                              "Caso: malha e solver"),
    "Post-processing": ("Postproceso", "Post-traitement", "Postprocessing", "Pós-processamento"),
    "Cameras": ("Cámaras", "Caméras", "Kameras", "Câmaras"),
    "Review and enqueue": ("Revisar y encolar", "Vérifier et mettre en file", "Prüfen und einreihen",
                           "Rever e pôr na fila"),
    "no STEP": ("sin STEP", "pas de STEP", "kein STEP", "sem STEP"),
    "{n} parts without zone": ("{n} piezas sin zona", "{n} pièces sans zone", "{n} Teile ohne Zone",
                               "{n} peças sem zona"),
    "confirmed": ("confirmado", "confirmé", "bestätigt", "confirmado"),
    "not confirmed": ("sin confirmar", "non confirmé", "nicht bestätigt", "não confirmado"),
    "{n} changes over {tpl}": ("{n} cambios sobre {tpl}", "{n} changements sur {tpl}", "{n} Änderungen an {tpl}",
                               "{n} alterações sobre {tpl}"),
    "{n} scenes": ("{n} escenas", "{n} scènes", "{n} Szenen", "{n} cenas"),
    "{n} cameras": ("{n} cámaras", "{n} caméras", "{n} Kameras", "{n} câmaras"),
    "{n} images": ("{n} imágenes", "{n} images", "{n} Bilder", "{n} imagens"),
    # ---- new run: geometry
    "A .step or .stp file is expected": ("Se espera un .step o .stp", "Un fichier .step ou .stp est attendu",
                                         "Eine .step- oder .stp-Datei wird erwartet", "Espera-se um .step ou .stp"),
    "Reading {name}…": ("Leyendo {name}…", "Lecture de {name}…", "Lese {name}…", "A ler {name}…"),
    "Could not read the STEP: {error}": ("No se pudo leer el STEP: {error}", "Impossible de lire le STEP : {error}",
                                         "STEP konnte nicht gelesen werden: {error}",
                                         "Não foi possível ler o STEP: {error}"),
    "Checks": ("Comprobaciones", "Vérifications", "Prüfungen", "Verificações"),
    "{n} of {total} solids with a zone": ("{n} de {total} sólidos con zona", "{n} sur {total} solides avec zone",
                                          "{n} von {total} Körpern mit Zone", "{n} de {total} sólidos com zona"),
    "Every zone in a single force group (Σ groups = total)": (
        "Cada zona en un único grupo de fuerzas (Σ grupos = total)",
        "Chaque zone dans un seul groupe d'efforts (Σ groupes = total)",
        "Jede Zone in genau einer Kraftgruppe (Σ Gruppen = Gesamt)",
        "Cada zona num único grupo de forças (Σ grupos = total)"),
    "{n} of {total} force groups with parts": ("{n} de {total} grupos de fuerzas con piezas",
                                               "{n} sur {total} groupes d'efforts avec pièces",
                                               "{n} von {total} Kraftgruppen mit Teilen",
                                               "{n} de {total} grupos de forças com peças"),
    "Symmetric S_ pairs in the same zone": ("Pares simétricos S_ en la misma zona",
                                            "Paires symétriques S_ dans la même zone",
                                            "Symmetrische S_-Paare in derselben Zone",
                                            "Pares simétricos S_ na mesma zona"),
    "{n} wheel solids (rotating wall)": ("{n} sólidos de rueda (pared rotante)",
                                         "{n} solides de roue (paroi tournante)",
                                         "{n} Radkörper (rotierende Wand)", "{n} sólidos de roda (parede rotativa)"),
    "{n} by default rule": ("{n} por regla por defecto", "{n} par règle par défaut", "{n} per Standardregel",
                            "{n} por regra predefinida"),
    "Parts per zone": ("Piezas por zona", "Pièces par zone", "Teile pro Zone", "Peças por zona"),
    "Unassigned": ("Sin asignar", "Non attribué", "Nicht zugeordnet", "Sem atribuição"),
    "unassigned": ("sin asignar", "non attribué", "nicht zugeordnet", "sem atribuição"),
    "no rule": ("sin regla", "sans règle", "keine Regel", "sem regra"),
    "default": ("defecto", "défaut", "Standard", "predefinida"),
    "Derived quantities": ("Magnitudes derivadas", "Grandeurs dérivées", "Abgeleitete Größen",
                           "Grandezas derivadas"),
    "Confirm": ("Confirmar", "Confirmer", "Bestätigen", "Confirmar"),
    "Family": ("Familia", "Famille", "Familie", "Família"),
    "none": ("ninguna", "aucune", "keine", "nenhuma"),
    "Fluent zone": ("Zona Fluent", "Zone Fluent", "Fluent-Zone", "Zona Fluent"),
    "Force group": ("Grupo de fuerzas", "Groupe d'efforts", "Kraftgruppe", "Grupo de forças"),
    "Boundary": ("Contorno", "Condition limite", "Randbedingung", "Contorno"),
    "Rule": ("Regla", "Règle", "Regel", "Regra"),
    "yes": ("sí", "oui", "ja", "sim"),
    "no (clipped)": ("no (se recorta)", "non (coupé)", "nein (abgeschnitten)", "não (cortado)"),
    "Wall": ("Pared", "Paroi", "Wand", "Parede"),
    "Rotating wall": ("Pared rotante", "Paroi tournante", "Rotierende Wand", "Parede rotativa"),
    "Moving with the ground": ("Móvil con el suelo", "Mobile avec le sol", "Bewegt mit dem Boden",
                               "Móvel com o solo"),
    "Explicit rule": ("Regla explícita", "Règle explicite", "Explizite Regel", "Regra explícita"),
    "Default rule": ("Regla por defecto", "Règle par défaut", "Standardregel", "Regra predefinida"),
    "x max − x min of the global bounding box of all the parts.": (
        "x max − x min de la bounding box global de todas las piezas.",
        "x max − x min de la boîte englobante globale de toutes les pièces.",
        "x max − x min der globalen Bounding Box aller Teile.",
        "x max − x min da bounding box global de todas as peças."),
    "Frontal projection (plane normal to x) of the full car, union of all the parts.": (
        "Proyección frontal (plano normal a x) del coche completo, unión de todas las piezas.",
        "Projection frontale (plan normal à x) de la voiture complète, union de toutes les pièces.",
        "Frontalprojektion (Ebene normal zu x) des ganzen Fahrzeugs, Vereinigung aller Teile.",
        "Projeção frontal (plano normal a x) do carro completo, união de todas as peças."),
    "Domain floor": ("Suelo del dominio", "Sol du domaine", "Domänenboden", "Solo do domínio"),
    "Global minimum z (bottom face of RAD).": ("z mínima global (cara inferior de RAD).",
                                               "z minimal global (face inférieure de RAD).",
                                               "Globales minimales z (Unterseite von RAD).",
                                               "z mínimo global (face inferior de RAD)."),
    "axle": ("eje", "essieu", "Achse", "eixo"),
    "Axis +y. Contact velocity = −U î, same as the ground.": (
        "Eje +y. Velocidad del contacto = −U î, igual que el suelo.",
        "Axe +y. Vitesse au contact = −U î, comme le sol.",
        "Achse +y. Kontaktgeschwindigkeit = −U î, wie der Boden.",
        "Eixo +y. Velocidade no contacto = −U î, igual ao solo."),
    # ---- new run: viewer
    "No geometry": ("Sin geometría", "Pas de géométrie", "Keine Geometrie", "Sem geometria"),
    "Color: force zone": ("Color: zona de fuerzas", "Couleur : zone d'efforts", "Farbe: Kraftzone",
                          "Cor: zona de forças"),
    "Color: boundary type": ("Color: tipo de contorno", "Couleur : type de limite", "Farbe: Randtyp",
                             "Cor: tipo de contorno"),
    "Color: status": ("Color: estado", "Couleur : état", "Farbe: Status", "Cor: estado"),
    "Half car (y ≥ 0)": ("Medio coche (y ≥ 0)", "Demi-voiture (y ≥ 0)", "Halbes Fahrzeug (y ≥ 0)",
                         "Meio carro (y ≥ 0)"),
    "Problems only": ("Solo problemas", "Problèmes seulement", "Nur Probleme", "Só problemas"),
    "Fit": ("Encuadrar", "Cadrer", "Einpassen", "Enquadrar"),
    "{n} solids": ("{n} sólidos", "{n} solides", "{n} Körper", "{n} sólidos"),
    "{n} unassigned": ("{n} sin asignar", "{n} non attribués", "{n} nicht zugeordnet", "{n} sem atribuição"),
    # ---- new run: case
    "Reset": ("Restablecer", "Réinitialiser", "Zurücksetzen", "Repor"),
    "Conditions and solver": ("Condiciones y solver", "Conditions et solveur", "Bedingungen und Solver",
                              "Condições e solver"),
    "Mesh": ("Malla", "Maillage", "Netz", "Malha"),
    "Domain and BOIs": ("Dominio y BOIs", "Domaine et BOI", "Domäne und BOIs", "Domínio e BOIs"),
    "Next": ("Siguiente", "Suivant", "Weiter", "Seguinte"),
    "Coefficients": ("Coeficientes", "Coefficients", "Beiwerte", "Coeficientes"),
    "With L from the geometry and ρ, μ from case.yaml.": ("Con L de la geometría y ρ, μ de case.yaml.",
                                                          "Avec L de la géométrie et ρ, μ de case.yaml.",
                                                          "Mit L aus der Geometrie und ρ, μ aus case.yaml.",
                                                          "Com L da geometria e ρ, μ de case.yaml."),
    "Factor 2: Fluent integrates half the car and A_ref is that of the full car.": (
        "Factor 2: Fluent integra medio coche y A_ref es la del coche completo.",
        "Facteur 2 : Fluent intègre une demi-voiture et A_ref est celle de la voiture complète.",
        "Faktor 2: Fluent integriert das halbe Fahrzeug, A_ref ist die des ganzen Fahrzeugs.",
        "Fator 2: o Fluent integra meio carro e A_ref é a do carro completo."),
    "U inlet and ground (m/s)": ("U inlet y suelo (m/s)", "U entrée et sol (m/s)", "U Einlass und Boden (m/s)",
                                 "U entrada e solo (m/s)"),
    "Iterations": ("Iteraciones", "Itérations", "Iterationen", "Iterações"),
    "Average of last (it)": ("Media últimas (it)", "Moyenne des dernières (it)", "Mittel der letzten (it)",
                             "Média das últimas (it)"),
    "Autosave every (it, 0 = off)": ("Autoguardado cada (it, 0 = no)", "Sauvegarde auto toutes les (it, 0 = non)",
                                     "Autospeichern alle (it, 0 = aus)", "Gravação automática a cada (it, 0 = não)"),
    "Processes": ("Procesos", "Processus", "Prozesse", "Processos"),
    "Precision": ("Precisión", "Précision", "Genauigkeit", "Precisão"),
    "Wall ω (SST)": ("ω en pared (SST)", "ω à la paroi (SST)", "ω an der Wand (SST)", "ω na parede (SST)"),
    "Surface min. (mm)": ("Superficie mín. (mm)", "Surface min. (mm)", "Oberfläche min. (mm)",
                          "Superfície mín. (mm)"),
    "Surface max. (mm)": ("Superficie máx. (mm)", "Surface max. (mm)", "Oberfläche max. (mm)",
                          "Superfície máx. (mm)"),
    "Near BOI (mm)": ("BOI cercano (mm)", "BOI proche (mm)", "Nahes BOI (mm)", "BOI próximo (mm)"),
    "Wake BOI (mm)": ("BOI estela (mm)", "BOI sillage (mm)", "Nachlauf-BOI (mm)", "BOI esteira (mm)"),
    "Prism layers": ("Capas prismáticas", "Couches prismatiques", "Prismenschichten", "Camadas prismáticas"),
    "First height (mm)": ("Primera altura (mm)", "Première hauteur (mm)", "Erste Höhe (mm)",
                          "Primeira altura (mm)"),
    "Transition ratio": ("Transition ratio", "Transition ratio", "Transition ratio", "Transition ratio"),
    "Volume": ("Volumen", "Volume", "Volumen", "Volume"),
    # ---- new run: cameras and review
    "Default": ("Por defecto", "Par défaut", "Standard", "Predefinidas"),
    "Own for this run": ("Propias de esta run", "Propres à ce calcul", "Eigene dieser Simulation",
                         "Próprias desta simulação"),
    "Edit": ("Editar", "Modifier", "Bearbeiten", "Editar"),
    "None": ("Ninguna", "Aucune", "Keine", "Nenhuma"),
    "Load the geometry first": ("Carga primero la geometría", "Chargez d'abord la géométrie",
                                "Zuerst die Geometrie laden", "Carregue primeiro a geometria"),
    "Name": ("Nombre", "Nom", "Name", "Nome"),
    "Compare with": ("Comparar con", "Comparer avec", "Vergleichen mit", "Comparar com"),
    "Enqueue": ("Encolar", "Mettre en file", "Einreihen", "Pôr na fila"),
    "{n} own cameras": ("{n} cámaras propias", "{n} caméras propres", "{n} eigene Kameras", "{n} câmaras próprias"),
    "Could not clone: {error}": ("No se pudo clonar: {error}", "Clonage impossible : {error}",
                                 "Klonen fehlgeschlagen: {error}", "Não foi possível clonar: {error}"),
    # ---- camera generator
    "Run cameras": ("Cámaras de la run", "Caméras du calcul", "Kameras der Simulation", "Câmaras da simulação"),
    "Done": ("Hecho", "Terminé", "Fertig", "Feito"),
    "Reference views": ("Vistas de referencia", "Vues de référence", "Referenzansichten", "Vistas de referência"),
    "Iso front L": ("Iso del. izq", "Iso AV G", "Iso vorne L", "Iso diant. esq"),
    "Iso front R": ("Iso del. der", "Iso AV D", "Iso vorne R", "Iso diant. dir"),
    "Front": ("Delante", "Avant", "Vorne", "Frente"),
    "Iso rear L": ("Iso tras. izq", "Iso AR G", "Iso hinten L", "Iso tras. esq"),
    "Iso rear R": ("Iso tras. der", "Iso AR D", "Iso hinten R", "Iso tras. dir"),
    "Rear": ("Detrás", "Arrière", "Hinten", "Trás"),
    "Left": ("Izquierda", "Gauche", "Links", "Esquerda"),
    "Right": ("Derecha", "Droite", "Rechts", "Direita"),
    "Top": ("Arriba", "Dessus", "Oben", "Cima"),
    "Iso bottom front": ("Iso inf. del.", "Iso dessous AV", "Iso unten vorne", "Iso inf. diant."),
    "Bottom": ("Abajo", "Dessous", "Unten", "Baixo"),
    "Camera for Fluent (m)": ("Cámara para Fluent (m)", "Caméra pour Fluent (m)", "Kamera für Fluent (m)",
                              "Câmara para o Fluent (m)"),
    "Apply": ("Aplicar", "Appliquer", "Anwenden", "Aplicar"),
    "Saved cameras": ("Cámaras guardadas", "Caméras enregistrées", "Gespeicherte Kameras", "Câmaras guardadas"),
    "Save view": ("Guardar vista", "Enregistrer la vue", "Ansicht speichern", "Guardar vista"),
    "Could not read the camera: {error}": ("No se pudo leer la cámara: {error}",
                                           "Impossible de lire la caméra : {error}",
                                           "Kamera konnte nicht gelesen werden: {error}",
                                           "Não foi possível ler a câmara: {error}"),
    "Go": ("Ir", "Aller", "Gehe zu", "Ir"),
    "Update": ("Actualizar", "Mettre à jour", "Aktualisieren", "Atualizar"),
    # ---- server messages (HTTPException details without values)
    "run not found": ("run no encontrada", "calcul introuvable", "Simulation nicht gefunden",
                      "simulação não encontrada"),
    "invalid name or project (letters, digits, _ . -)": (
        "nombre o proyecto no válido (letras, números, _ . -)",
        "nom ou projet invalide (lettres, chiffres, _ . -)",
        "ungültiger Name oder Projekt (Buchstaben, Ziffern, _ . -)",
        "nome ou projeto inválido (letras, números, _ . -)"),
    "invalid camera name (letters, digits, _ . -)": (
        "nombre de cámara no válido (letras, números, _ . -)",
        "nom de caméra invalide (lettres, chiffres, _ . -)",
        "ungültiger Kameraname (Buchstaben, Ziffern, _ . -)",
        "nome de câmara inválido (letras, números, _ . -)"),
    "the tools section can only be changed on the PC (case.yaml), not from the GUI": (
        "la sección tools solo se puede cambiar en el PC (case.yaml), no desde la GUI",
        "la section tools ne peut être modifiée que sur le PC (case.yaml), pas depuis la GUI",
        "der Abschnitt tools kann nur am PC (case.yaml) geändert werden, nicht in der GUI",
        "a secção tools só pode ser alterada no PC (case.yaml), não na GUI"),
    "STEP not validated": ("STEP no validado", "STEP non validé", "STEP nicht validiert", "STEP não validado"),
    "the geometry has naming errors: fix them in SolidWorks": (
        "la geometría tiene errores de nombres: corrige en SolidWorks",
        "la géométrie a des erreurs de noms : corrigez-les dans SolidWorks",
        "die Geometrie hat Namensfehler: in SolidWorks korrigieren",
        "a geometria tem erros de nomes: corrija no SolidWorks"),
    "the run is neither queued nor running": ("la run no está en cola ni en marcha",
                                              "le calcul n'est ni en file ni en cours",
                                              "die Simulation ist weder eingereiht noch läuft sie",
                                              "a simulação não está em fila nem em curso"),
    "cannot requeue": ("no se puede reencolar", "impossible de remettre en file", "kann nicht erneut eingereiht werden",
                       "não é possível repor na fila"),
    "cannot delete a queued or running run": ("no se puede eliminar una run en cola o en marcha",
                                              "impossible de supprimer un calcul en file ou en cours",
                                              "eine eingereihte oder laufende Simulation kann nicht gelöscht werden",
                                              "não é possível eliminar uma simulação em fila ou em curso"),
    "the run does not keep its STEP": ("la run no conserva su STEP", "le calcul ne conserve pas son STEP",
                                       "die Simulation hat ihr STEP nicht mehr", "a simulação não conserva o seu STEP"),
}


def tr(text: str, lang: str) -> str:
    """text (English) in lang; English if lang is en or the text has no translation."""
    col = _COL.get(lang)
    if col is None:
        return text
    row = _T.get(text)
    return row[col] if row else text


def prefs(cookies) -> tuple[str, str]:
    """(language, theme) from the request cookies, with defaults for missing or unknown values."""
    lang = cookies.get(COOKIE_LANG)
    th = cookies.get(COOKIE_THEME)
    return (lang if lang in LANGS else DEFAULT_LANG), (th if th in THEMES else DEFAULT_THEME)


def _client():
    try:
        from nicegui import context
        return context.client
    except Exception:  # noqa: BLE001 - outside a NiceGUI page (tests, server code)
        return None


def set_client_prefs(lang: str, theme_: str) -> None:
    c = _client()
    if c is not None:
        c.tunnelless_prefs = (lang, theme_)


def lang() -> str:
    c = _client()
    return getattr(c, "tunnelless_prefs", (DEFAULT_LANG, DEFAULT_THEME))[0]


def theme() -> str:
    c = _client()
    return getattr(c, "tunnelless_prefs", (DEFAULT_LANG, DEFAULT_THEME))[1]


def t(text: str) -> str:
    """text in the language of the current page."""
    return tr(text, lang())
