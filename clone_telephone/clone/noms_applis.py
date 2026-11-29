"""Noms lisibles pour les applis (Android ne donne que des identifiants techniques)."""

from __future__ import annotations

CONNUES = {
    "com.whatsapp": "WhatsApp",
    "com.whatsapp.w4b": "WhatsApp Business",
    "com.facebook.katana": "Facebook",
    "com.facebook.orca": "Messenger",
    "com.facebook.lite": "Facebook Lite",
    "com.instagram.android": "Instagram",
    "com.instagram.barcelona": "Threads",
    "com.snapchat.android": "Snapchat",
    "com.zhiliaoapp.musically": "TikTok",
    "com.ss.android.ugc.trill": "TikTok",
    "com.twitter.android": "X (Twitter)",
    "org.telegram.messenger": "Telegram",
    "org.thoughtcrime.securesms": "Signal",
    "com.discord": "Discord",
    "com.linkedin.android": "LinkedIn",
    "com.pinterest": "Pinterest",
    "com.reddit.frontpage": "Reddit",
    "com.spotify.music": "Spotify",
    "deezer.android.app": "Deezer",
    "com.netflix.mediaclient": "Netflix",
    "com.disney.disneyplus": "Disney+",
    "com.amazon.avod.thirdpartyclient": "Prime Video",
    "com.amazon.mShop.android.shopping": "Amazon",
    "com.google.android.youtube": "YouTube",
    "com.canal.android.canal": "CANAL+",
    "fr.francetv.pluzz": "france.tv",
    "fr.m6.m6replay": "M6+",
    "fr.tf1.mytf1": "TF1+",
    "com.leboncoin": "leboncoin",
    "fr.leboncoin": "leboncoin",
    "com.vinted": "Vinted",
    "fr.vinted": "Vinted",
    "com.ubercab": "Uber",
    "com.ubercab.eats": "Uber Eats",
    "com.deliveroo.orderapp": "Deliveroo",
    "com.mcdo.mcdonalds": "McDonald's",
    "com.sncf.fusion": "SNCF Connect",
    "com.blablacar.android": "BlaBlaCar",
    "com.waze": "Waze",
    "com.doctolib.android": "Doctolib",
    "fr.ameli.android": "ameli",
    "fr.gouv.impots": "impots.gouv",
    "fr.laposte.idn": "L'Identité Numérique La Poste",
    "com.paypal.android.p2pmobile": "PayPal",
    "com.revolut.revolut": "Revolut",
    "com.lydia": "Lydia",
    "com.zoom.videomeetings": "Zoom",
    "us.zoom.videomeetings": "Zoom",
    "com.microsoft.teams": "Microsoft Teams",
    "com.microsoft.office.outlook": "Outlook",
    "com.microsoft.office.officehubrow": "Microsoft 365",
    "com.skype.raider": "Skype",
    "com.dropbox.android": "Dropbox",
    "com.shazam.android": "Shazam",
    "com.duolingo": "Duolingo",
    "com.king.candycrushsaga": "Candy Crush Saga",
    "com.supercell.clashofclans": "Clash of Clans",
    "com.supercell.clashroyale": "Clash Royale",
    "com.supercell.brawlstars": "Brawl Stars",
    "com.roblox.client": "Roblox",
    "com.mojang.minecraftpe": "Minecraft",
    "com.oracle2015.budget": "Oracle (budget)",
}

MOTS_SANS_SENS = {
    "com", "org", "net", "fr", "de", "io", "co", "uk", "eu", "app", "apps", "android",
    "mobile", "client", "main", "application", "www", "free", "prod", "release", "ui",
}


def nom_appli(paquet: str) -> str:
    if paquet in CONNUES:
        return CONNUES[paquet]
    morceaux = [m for m in paquet.split(".") if m.lower() not in MOTS_SANS_SENS and not m.isdigit()]
    if not morceaux:
        return paquet
    # En général le nom de l'appli est le dernier morceau parlant (ou l'éditeur s'il n'y en a qu'un).
    mot = morceaux[-1] if len(morceaux[-1]) > 2 else max(morceaux, key=len)
    return mot.replace("_", " ").capitalize()
