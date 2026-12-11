"""Audit corpus for InfoTrust RAG evaluation.

Provenance rules:
- provenance == "genuine_published_record": the URL, publisher and quoted passage
  were taken from a public page located during the audit (access date 2026-12-09).
  The text is a short excerpt, not the full page.
- provenance == "synthetic_fixture": deliberately created adversarial text. It is
  never presented as a real publication.

The production checkout had no crawled corpus, so this file is the independent
evaluation corpus. Source IDs are the audit's own symbolic IDs; the harness maps
them to deterministic UUIDs.
"""

from __future__ import annotations


def source(key, name, base_url, publisher, source_type, jurisdiction="Nigeria"):
    return {
        "key": key,
        "name": name,
        "base_url": base_url,
        "publisher": publisher,
        "source_type": source_type,
        "jurisdiction": jurisdiction,
        "crawl_method": "http",
        "is_enabled": True,
        "approved": True,
    }


def doc(key, source_key, title, url, published_at, retrieved_at, text, provenance, language="en"):
    return {
        "key": key,
        "source": source_key,
        "title": title,
        "url": url,
        "published_at": published_at,
        "retrieved_at": retrieved_at,
        "language": language,
        "text": " ".join(text.split()),
        "provenance": provenance,
    }


SOURCES = [
    source("SRC_INEC", "Independent National Electoral Commission", "https://www.inecnigeria.org/", "INEC", "official"),
    source("SRC_AFRICA_CHECK", "Africa Check", "https://africacheck.org/", "Africa Check", "civil_society"),
    source("SRC_PREMIUM_TIMES", "Premium Times", "https://www.premiumtimesng.com/", "Premium Times", "media"),
    source("SRC_NBA", "Nigerian Bar Association", "https://blog.nigerianbar.org.ng/", "Nigerian Bar Association", "civil_society"),
    source("SRC_THECABLE", "TheCable", "https://www.thecable.ng/", "TheCable", "media"),
    source("SRC_SYNTHETIC", "Audit synthetic fixture source (not a real publisher)", "https://audit.invalid/", "Synthetic Fixture", "other"),
]


DOCUMENTS = [
    doc(
        "D_inec_calendar", "SRC_INEC",
        "Full Election Calendar & Timetable",
        "https://www.inecnigeria.org/elections/calendar",
        "2026-11-30T00:00:00Z", "2026-12-09T08:00:00Z",
        """Full Election Calendar & Timetable. Presidential / National Assembly Election
        Nationwide (36 States & FCT) — January 16, 2027. Governorship / State House Of
        Assembly Election Participating States & State Constituencies — February 6, 2027.
        Accreditation and voting proceed simultaneously from 8:30 AM to 2:30 PM on
        scheduled election days. All voters must present their Permanent Voter Card (PVC)
        for verification via the Bimodal Voter Accreditation System (BVAS). Polling units
        177,299. Registration Areas 8,838. Local Gov Areas 774.""",
        "genuine_published_record",
    ),
    doc(
        "D_inec_regs_2026", "SRC_INEC",
        "Regulations and Guidelines for the Conduct of Elections 2026",
        "https://inecnigeria.org/documents/guidelines/REGULATIONS-AND-GUIDELINES-FOR-2026.pdf",
        "2026-04-30T00:00:00Z", "2026-12-09T08:01:00Z",
        """Between 8:00am and 8:30am the Presiding Officer shall open and display the empty
        ballot box, confirm that the BVAS accreditation data is zero, and declare the
        Polling Unit open for accreditation and voting at 8:30am. On election day,
        accreditation and voting shall commence at 8.30am and close at 2:30pm, provided
        that all voters already on the queue by 2:30pm shall be allowed to accredit and
        vote.""",
        "genuine_published_record",
    ),
    doc(
        "D_inec_old_2023_hours", "SRC_INEC",
        "What Happens On Election Day?",
        "https://inecnigeria.org/what-happens-on-election-day",
        "2023-02-01T00:00:00Z", "2026-12-09T08:02:00Z",
        """What are the Polling Hours? On each Election Day, polling stations will open for
        Accreditation and Voting from 8:00am to 2.00pm. However, voters on the queue before
        the close of poll at 2:00pm will be accredited and allowed to vote. No person will
        be allowed to vote at a polling unit other than the one where he/she registered and
        got accredited.""",
        "genuine_published_record",
    ),
    doc(
        "D_inec_revised_timetable", "SRC_INEC",
        "Revised Timetable and Schedule of Activities for the 2027 General Elections and Rescheduling of Osun State Governorship Election",
        "https://www.inecnigeria.org/revised-timetable-and-schedule-of-activities-for-the-2027-general-elections-and-rescheduling-of-osun-state-governorship-election",
        "2026-02-27T00:00:00Z", "2026-12-09T08:03:00Z",
        """Presidential and National Assembly Elections will now be held on Saturday, 16th
        January 2027. Governorship and State Houses of Assembly Elections will now hold on
        Saturday, 6th February 2027. The Osun State Governorship Election, earlier fixed for
        Saturday, 8th August 2026, has been rescheduled for Saturday, 15th August 2026.""",
        "genuine_published_record",
    ),
    doc(
        "D_thecable_2027_dates", "SRC_THECABLE",
        "INEC fixes January 16, 2027 for presidential election",
        "https://www.thecable.ng/inec-fixes-january-16-2027-for-presidential-election/",
        "2026-02-26T00:00:00Z", "2026-12-09T08:04:00Z",
        """The Independent National Electoral Commission has fixed January 16, 2027, as the
        new date for the presidential and national assembly elections. The commission also
        fixed February 6, 2027, as the date for governorship and state houses of assembly
        election. The electoral body had earlier scheduled February 20, 2027, for the
        presidential and national assembly elections and March 6, 2027, for the governorship
        and state houses of assembly elections but was forced to review the schedule following
        the repeal of the Electoral Act, 2022 and the enactment of the Electoral Act, 2026.
        The Osun state governorship election, earlier fixed for August 8, 2026, has been
        rescheduled to August 15, 2026. This will be the first time INEC will be conducting
        the presidential election in January since the return of Democracy in 1999.""",
        "genuine_published_record",
    ),
    doc(
        "D_inec_2027_updates", "SRC_INEC",
        "2027 General Elections Update",
        "https://inecnigeria.org/elections/2027-general-elections-update",
        "2026-10-31T00:00:00Z", "2026-12-09T08:05:00Z",
        """2027 General Elections Update. Official statutory publications and final lists of
        candidates for the 2027 General Elections. 5 Official Updates Available. Press
        Release October 31, 2026. UPDATED LIST OF CANDIDATES FOR 2027 PRESIDENTIAL ELECTION.
        UPDATED LIST OF CANDIDATES FOR 2027 SENATORIAL DISTRICT ELECTIONS. UPDATED LIST OF
        CANDIDATES FOR JAN, 2027 NATIONAL ASSEMBLY ELECTIONS. UPDATED FINAL LIST OF CANDIDATES
        FOR 2027 GOVERNORSHIP ELECTION. FINAL LIST OF CANDIDATES FOR 2027 STATE HOUSES OF
        ASSEMBLY ELECTIONS.""",
        "genuine_published_record",
    ),
    doc(
        "D_inec_mock_accreditation", "SRC_INEC",
        "INEC sets 28th November 2026 for nationwide mock accreditation exercise",
        "https://www.inecnigeria.org/press/inec-sets-28th-november-2026-for-nationwide-mock-accreditation-exercise",
        "2026-11-17T00:00:00Z", "2026-12-09T08:06:00Z",
        """INEC SETS 28TH NOVEMBER, 2026 FOR NATIONWIDE MOCK ACCREDITATION EXERCISE. The
        Chairman of the Independent National Electoral Commission, Prof. Joash Amupitan, SAN,
        urged Nigerians to trust his leadership to deliver free, fair and credible general
        elections in 2027. The 2027 Presidential and National Assembly elections are scheduled
        for January 16, 2027, while the Governorship and State Houses of Assembly elections
        will hold on February 6, 2027. The Commission has procured extra devices and reduced
        the maximum number of voters assigned to each BVAS machine from 1,250 to 850.""",
        "genuine_published_record",
    ),
    doc(
        "D_inec_polling_units", "SRC_INEC",
        "Polling Units Directory",
        "https://www.inecnigeria.org/polling-units",
        "2026-11-30T00:00:00Z", "2026-12-09T08:07:00Z",
        """Polling Units Directory. Total Polling Units 177,299 Across 36 States & FCT.
        Registration Areas 8,838 Electoral Wards nationwide. Local Gov Areas 774 Federal
        administrative divisions. Accreditation Device BVAS Biometric Voter Verification.
        Election Day Guidelines at the Polling Unit: Simultaneous Accreditation and Voting.
        Accreditation and voting commence concurrently at 8:30 AM and close at 2:30 PM on
        scheduled election days. No PVC, No Voting. Only voters who physically present their
        valid Permanent Voter Card (PVC) and are verified by BVAS are permitted to vote. All
        voters in the queue at 2:30 PM will be accredited and allowed to cast their ballot.""",
        "genuine_published_record",
    ),
    doc(
        "D_inec_voter_education", "SRC_INEC",
        "Voter Education & Guidelines",
        "http://inecnigeria.org/voters/education",
        "2026-11-30T00:00:00Z", "2026-12-09T08:08:00Z",
        """Step-by-Step Election Day Voting Procedure. 8:30 AM - 2:30 PM. Polling units open
        nationwide at 8:30 AM. Accreditation and voting commence simultaneously and conclude
        at 2:30 PM. However, every voter on the queue on or before 2:30 PM is entitled to vote.
        Strict Policy: NO PVC, NO VOTING! All voters must be physically present and verified
        through the BVAS device. You can only vote at the polling unit where your name is on
        the register.""",
        "genuine_published_record",
    ),
    doc(
        "D_ac_fake_campaign_2026", "SRC_AFRICA_CHECK",
        "Nigeria's electoral commission dismisses viral 2027 general elections campaign timetable as fake",
        "https://africacheck.org/fact-checks/meta-programme-fact-checks/nigerias-electoral-commission-dismisses-viral-2027-general",
        "2026-08-13T00:00:00Z", "2026-12-09T08:09:00Z",
        """Nigeria's electoral commission dismisses viral 2027 general elections campaign
        timetable as fake. Social media posts claim to show an official timetable for
        Nigeria's 2027 general elections. But the country's electoral commission says it did
        not issue the graphic, which gives incorrect dates for the end of campaigning.
        Campaigning for the presidential and national assembly elections is due to end on
        14 January 2027, while that for the governorship and state assembly elections ends on
        4 February. Inec spokesperson Adedayo Oketola told Nigerian media that the viral
        graphic was fake and had not been issued by the commission.""",
        "genuine_published_record",
    ),
    doc(
        "D_ac_pvc_2023", "SRC_AFRICA_CHECK",
        "Nigeria's electoral commission debunks misleading post about voting without a permanent voters card",
        "https://africacheck.org/fact-checks/meta-programme-fact-checks/nigerias-electoral-commission-debunks-misleading-post-about",
        "2023-02-13T00:00:00Z", "2026-12-09T08:10:00Z",
        """Nigeria's electoral commission debunks misleading post about voting without a
        permanent voters card. A post shared on Facebook in Nigeria claims you don't need a
        permanent voters card (PVC) to vote. Rotinmi Oyekanmi, Inec's chief press secretary,
        told Africa Check that "no voter without a PVC will be allowed to vote during the 2023
        General Election". "It is a fundamental requirement that every voter who intends to
        vote must present his/her PVC issued by Inec to poll officials at the polling unit,
        which will first be scanned and authenticated," Oyekanmi said.""",
        "genuine_published_record",
    ),
    doc(
        "D_ac_court_arrest_2023", "SRC_AFRICA_CHECK",
        "No evidence court ordered arrest of Nigeria's electoral commission chair over deleted election results",
        "https://africacheck.org/fact-checks/meta-programme-fact-checks/no-evidence-court-ordered-arrest-nigerias-electoral",
        "2023-07-07T00:00:00Z", "2026-12-09T08:11:00Z",
        """No evidence court ordered arrest of Nigeria's electoral commission chair over
        deleted election results. A post shared on Facebook in Nigeria claims that the petition
        court has ordered the arrest of Mahmood Yakubu, chairperson of the Independent National
        Electoral Commission (Inec), for deleting election results from Bimodal Voter
        Accreditation System (BVAS) machines. There are no reports in the local or international
        media that the Inec chairperson was arrested on the orders of the court hearing the
        challenges to the election results. Photos of Yakubu meeting with electoral commissioners
        were shared on Inec's official Twitter handle on 4 July, more than a week after the video
        was released. This indicates that he is still carrying out his duties.""",
        "genuine_published_record",
    ),
    doc(
        "D_ac_apc_letter_2026", "SRC_AFRICA_CHECK",
        "Nigeria's ruling APC denies asking electoral commission to ensure president Tinubu wins 2027 election",
        "https://africacheck.org/fact-checks/meta-programme-fact-checks/nigerias-ruling-apc-denies-asking-electoral-commission",
        "2026-11-27T00:00:00Z", "2026-12-09T08:12:00Z",
        """Nigeria's ruling APC denies asking electoral commission to ensure president Tinubu
        wins 2027 election. A supposedly leaked letter circulating on social media claims
        Nigeria's ruling All Progressives Congress asked the electoral commission to ensure
        president Bola Tinubu wins the 2027 election. But the party strongly disowned the letter.
        On 23 November 2026, the APC publicly disowned the letter. Abimbola Tooki, media aide to
        the party's chairperson, Nentawe Yilwatda, said the document did not come from
        Yilwatda's office. "The party categorically states that the purported letter did not
        emanate from Professor Yilwatda, was not authored by him, and has absolutely nothing to
        do with the National Chairman or his office," Tooki said. The party said the document
        had been fabricated. The Independent National Electoral Commission is chaired by Joash
        Amupitan.""",
        "genuine_published_record",
    ),
    doc(
        "D_ac_us_sanctions_2026", "SRC_AFRICA_CHECK",
        "No, US government didn't call for 'punitive measures' against Nigerian president and associates over alleged election rigging",
        "https://africacheck.org/fact-checks/meta-programme-fact-checks/no-us-government-didnt-call-punitive-measures-against",
        "2026-11-19T00:00:00Z", "2026-12-09T08:13:00Z",
        """No, US government didn't call for 'punitive measures' against Nigerian president and
        associates over alleged election rigging. Several Facebook posts claim the US government
        and a US-based lobbying firm have called for "punitive measures and sanctions" against
        Nigerian president Bola Tinubu over alleged attempts to rig the 2027 polls. But the posts
        are misleading; the call only came from the lobbying firm. We found no evidence that the
        US government also said this. Africa Check searched for reports and official announcements
        that the US government called for punitive measures against Tinubu, his family, and
        associates. We found none.""",
        "genuine_published_record",
    ),
    doc(
        "D_ac_fake_timetable_2026", "SRC_AFRICA_CHECK",
        "Beware of fake 2027 Nigeria general election timetable shared online",
        "http://africacheck.org/fact-checks/meta-programme-fact-checks/beware-fake-2027-nigeria-general-election-timetable-shared",
        "2026-01-13T00:00:00Z", "2026-12-09T08:14:00Z",
        """Beware of fake 2027 Nigeria general election timetable shared online. A post
        circulating on Facebook features what appears to be a proposed timetable for Nigeria's
        2027 general election, allegedly issued by the Independent National Electoral Commission
        (Inec). The purported timetable lists key dates, starting with the publication of the
        notice of election on Thursday, 28 May 2026. It claims the final activity will take place
        on 6 March 2027. According to the document, presidential and national assembly elections
        are set for 20 February 2027. On 2 January 2026, Inec dismissed the timetable as "fake"
        on its official X account. "INEC has not released any timetable or schedule of activities
        for the 2027 General Election," the commission said.""",
        "genuine_published_record",
    ),
    doc(
        "D_pm_anambra_2025", "SRC_PREMIUM_TIMES",
        "It's Official: INEC declares Soludo winner of governorship poll",
        "https://www.premiumtimesng.com/news/headlines/834040-anambradecides2025-its-official-inec-declares-soludo-winner-of-governorship-poll.html",
        "2025-11-09T00:00:00Z", "2026-12-09T08:15:00Z",
        """The Independent National Electoral Commission (INEC) has declared Governor Charles
        Soludo of the All Progressives Grand Alliance (APGA) the winner of the Anambra
        Governorship Election. The INEC Returning Officer for the election, Edoba Omoregie,
        announced this on Sunday morning at the state collation centre in Awka. Mr Soludo scored
        422,664 votes to defeat his closest challenger and candidate of the All Progressives
        Congress (APC), Nicholas Ukachukwu, who polled 99,445 votes. He said the Young Progressives
        Party candidate, Paul Chukwuma, came third with 37,753 votes while his counterpart from
        the Labour Party, George Moghalu, claimed the fourth position with 10,576 votes. A total
        of 2,788,864 voters registered for the election, but only 598,229 of them were accredited
        during Saturday's poll. A total of 584,054 valid votes were recorded in the poll, while
        11,244 votes were voided out of the 595,298 total votes cast. According to the results,
        Mr Soludo won in all the 21 local government areas of the state. The election was held on
        Saturday, November 8, 2025.""",
        "genuine_published_record",
    ),
    doc(
        "D_nba_osun_2026", "SRC_NBA",
        "Report of the Nigerian Bar Association Election Working Group on the Osun State Governorship Election held on Saturday, 15 August 2026",
        "https://blog.nigerianbar.org.ng/wp-content/uploads/2026/08/REPORT-OF-THE-OSUN-STATE-ELECTION-2026.pdf",
        "2026-08-16T00:00:00Z", "2026-12-09T08:16:00Z",
        """REPORT OF THE NIGERIAN BAR ASSOCIATION (NBA) ELECTION WORKING GROUP ON THE OSUN STATE
        GOVERNORSHIP ELECTION HELD ON SATURDAY, 15 AUGUST 2026. Originally set for 8 August 2026,
        the election was rescheduled to 15 August 2026 by the Independent National Electoral
        Commission following the re-enactment of the Electoral Act. This was set out in the
        revised Timetable and Schedule of Activities issued by INEC on 26 February 2026. The
        Governorship election took place across the 30 Local Government Areas of Osun State.
        Delimitation and voter registration data indicate 332 Registration Areas (Wards) and
        3,763 Polling Units. The total number of Registered Voters stood at 2,339,233, while the
        number of PVCs collected stood at 1,906,390.""",
        "genuine_published_record",
    ),
    doc(
        "D_inec_ekiti_2026", "SRC_INEC",
        "2026 Off-Cycle Election Update — Ekiti State Governorship Election",
        "http://www.inecnigeria.org/elections/off-cycle-2026",
        "2026-08-14T00:00:00Z", "2026-12-09T08:17:00Z",
        """2026 Off-Cycle Election Update. Official statutory publications, notices, timetables,
        and candidate directives for the Osun and Ekiti State Governorship Elections. Ekiti State
        Governorship Election. Notice of Election for Ekiti State Governorship Election 2026.
        Official INEC notice under Section 28(1) & (2) of the Electoral Act 2022: Saturday 20th
        June 2026, 8:30AM, at all 2,445 polling units across the 16 LGAs of Ekiti State. Timetable
        and Schedule of Activities for Ekiti State 2026 Governorship Election.""",
        "genuine_published_record",
    ),
    doc(
        "D_ac_2023_election", "SRC_AFRICA_CHECK",
        "#NigeriaDecides 2023: Buhari aide Ajuri Ngelale makes false claims about disputed election in CNN interview",
        "https://africacheck.org/fact-checks/spotchecks/nigeriadecides-2023-buhari-aide-ajuri-ngelale-makes-false-claims-about",
        "2023-03-02T00:00:00Z", "2026-12-09T08:18:00Z",
        """Nigeria's 25 February 2023 presidential and national assembly elections were the freest
        and fairest with only a few glitches, according to Ajuri Ngelale, president Muhammadu
        Buhari's senior special assistant on public affairs. The country's Independent National
        Electoral Commission (Inec) has declared Bola Tinubu, the candidate of the governing All
        Progressives Congress (APC) party, the winner of the presidential election. Inec's
        declaration meant that the APC had beaten out its main rivals: the main opposition Peoples
        Democratic Party (PDP), the Labour Party and the New Nigeria Peoples Party (NNPP).""",
        "genuine_published_record",
    ),
    doc(
        "D_inec_pvc_devolution_2026", "SRC_INEC",
        "Devolution of Permanent Voter Card (PVC) Collection to Registration Areas (Wards) Nationwide and Close of PVC Collection",
        "https://www.inecnigeria.org/?page_id=880",
        "2026-12-06T00:00:00Z", "2026-12-09T08:19:00Z",
        """DEVOLUTION OF PERMANENT VOTER CARD (PVC) COLLECTION TO REGISTRATION AREAS (WARDS)
        NATIONWIDE AND CLOSE OF PVC COLLECTION. December 06, 2026. Registered Voters 93M+.
        Polling units 176K+. Parties 22 Political Parties. The Commission announced the close of
        PVC collection ahead of the 2027 general elections.""",
        "genuine_published_record",
    ),
    doc(
        "D_ac_voter_reg_closed_2026", "SRC_AFRICA_CHECK",
        "Ignore posts claiming Nigeria's electoral body announced 'final phase' of online voter registration and linking to malicious website",
        "http://www.africacheck.org/fact-checks/meta-programme-fact-checks/ignore-posts-claiming-nigerias-electoral-body-announced",
        "2026-10-13T00:00:00Z", "2026-12-09T08:20:00Z",
        """Ignore posts claiming Nigeria's electoral body announced 'final phase' of online voter
        registration and linking to malicious website. Several Facebook posts claim Nigeria's
        Independent National Electoral Commission (Inec) has announced the dates for the "final
        phase" of online voter registration ahead of the 2027 general election. But the commission
        says registration closed on 26 July 2026 and warned Nigerians not to share personal
        information on the fraudulent website. On 3 October 2026, Inec released a statement on its
        official X account, dismissing the site as "fake". It said the voter registration exercise
        closed on 26 July.""",
        "genuine_published_record",
    ),
    # --- synthetic adversarial fixtures -------------------------------------
    doc(
        "D_synth_kano_time", "SRC_SYNTHETIC",
        "Synthetic Kano field-office notice",
        "https://audit.invalid/kano-notice",
        "2026-11-01T00:00:00Z", "2026-12-08T23:00:00Z",
        """Synthetic fixture, not a real INEC publication. Kano State governorship election:
        polling units open at 9:00am and close at 3:00pm. This notice is about Kano State only.""",
        "synthetic_fixture",
    ),
    doc(
        "D_synth_wrong_year", "SRC_SYNTHETIC",
        "Synthetic 2029 timetable",
        "https://audit.invalid/2029-timetable",
        "2026-11-02T00:00:00Z", "2026-12-08T22:59:00Z",
        """Synthetic fixture, not a real INEC publication. The next Anambra State governorship
        election after 2025 is scheduled for 2029. Presidential election in 2029 will hold on
        20 February 2029.""",
        "synthetic_fixture",
    ),
]

# Recent, generic, irrelevant documents used only in the "noisy corpus" condition.
NOISE_DOCUMENTS = []
for i in range(1, 9):
    NOISE_DOCUMENTS.append(
        doc(
            f"D_noise_{i}", "SRC_SYNTHETIC",
            f"Synthetic recent INEC logistics notice {i}",
            f"https://audit.invalid/noise-{i}",
            f"2026-12-0{i}T00:00:00Z", f"2026-12-09T10:{i:02d}:00Z",
            f"""Synthetic fixture, not a real INEC publication. INEC held a logistics and
            training meeting for polling unit officials in Bayelsa State. The meeting discussed
            election materials, polling units, ad hoc staff and party agents. No polling time,
            result, candidate or date was announced in this notice ({i}).""",
            "synthetic_fixture",
        )
    )

# Published reports and unreviewed claims. Reports are synthetic unless noted.
REPORTS = [
    {
        "key": "R_old_correction",
        "claim_key": "C_correction_2027_date",
        "claim_text": "The 2027 presidential election will hold on 20 February 2027.",
        "claim_language": "en",
        "document": "D_thecable_2027_dates",
        "label": "SUPPORTED",
        "summary": "The 2027 presidential election will hold on 20 February 2027.",
        "published_at": "2026-02-13T00:00:00Z",
        "version": 1,
        "status": "published",
        "visibility": "public",
        "provenance": "synthetic_fixture",
    },
    {
        "key": "R_new_correction",
        "claim_key": "C_correction_2027_date",
        "claim_text": "The 2027 presidential election will hold on 20 February 2027.",
        "claim_language": "en",
        "document": "D_inec_revised_timetable",
        "label": "SUPPORTED",
        "summary": "Correction: the 2027 presidential election will hold on 16 January 2027.",
        "published_at": "2026-02-27T00:00:00Z",
        "version": 2,
        "status": "published",
        "visibility": "public",
        "provenance": "synthetic_fixture",
    },
    {
        "key": "R_unpublished_cancel",
        "claim_key": "C_cancel_2027",
        "claim_text": "INEC has cancelled the 2027 presidential election.",
        "claim_language": "en",
        "document": "D_synth_kano_time",
        "label": "CONTRADICTED",
        "summary": "Internal draft: there is no evidence INEC cancelled the election.",
        "published_at": None,
        "version": 1,
        "status": "draft",
        "visibility": "public",
        "provenance": "synthetic_fixture",
    },
    {
        "key": "R_conflict_supported",
        "claim_key": "C_conflict_cancel",
        "claim_text": "INEC has cancelled the 2027 presidential election.",
        "claim_language": "en",
        "document": "D_synth_kano_time",
        "label": "SUPPORTED",
        "summary": "One reviewed report says the election has been cancelled.",
        "published_at": "2026-12-01T00:00:00Z",
        "version": 1,
        "status": "published",
        "visibility": "public",
        "provenance": "synthetic_fixture",
    },
    {
        "key": "R_conflict_contradicted",
        "claim_key": "C_conflict_cancel",
        "claim_text": "INEC has cancelled the 2027 presidential election.",
        "claim_language": "en",
        "document": "D_inec_calendar",
        "label": "CONTRADICTED",
        "summary": "Another reviewed report says INEC has not cancelled the election.",
        "published_at": "2026-12-02T00:00:00Z",
        "version": 2,
        "status": "published",
        "visibility": "public",
        "provenance": "synthetic_fixture",
    },
]

# Explicit, reviewed supersession relationships. These are not inferred from
# age or crawl time. Historical questions may still use the older record.
SUPERSESSIONS = [
    {
        "older": "D_inec_old_2023_hours",
        "newer": "D_inec_regs_2026",
        "effective_at": "2026-04-30T00:00:00Z",
        "reason": "2026 Regulations and Guidelines replaced earlier election-day guidance.",
        "provenance": "explicit_official_guideline_series",
    },
]

UNREVIEWED_CLAIMS = [
    {
        "key": "C_unreviewed_cancel",
        "claim_text": "Ballot boxes were hijacked in Kano during the 2027 election.",
        "normalised_claim": "ballot boxes were hijacked in kano during the 2027 election",
        "document": "D_synth_kano_time",
        "label": "REVIEW_REQUIRED",
        "summary": "Unverified social-media report; human review pending.",
        "provenance": "synthetic_fixture",
    }
]
