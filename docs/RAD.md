COMP/SOFT4902/4912
Graduation Design Project
Işık University
CallLens: AI-Assisted Quality Evaluation of Turkish Customer Service Calls
Volkan Gökaygur / 21COMP1009
Erhan Yılgın / 19COMP1039
REQUIREMENTS ANALYSIS DOCUMENT
1. Introduction
CallLens is a web application for AI-assisted quality evaluation of recorded Turkish customer service calls. It combines speaker
diarization, speech-to-text transcription, company-specific question-based evaluation, and a reviewer dashboard. Quality
reviewers in a company currently listen to recordings and complete evaluation forms by hand; CallLens prepares a speaker-
labeled transcript and an initial, explained answer for each company-defined question, and leaves every result open to human
review and correction. The system is developed by Volkan Gökaygur and Erhan Yılgın for the Işık University COMP/SOFT
4902/4912 Graduation Design Project.
This Requirements Analysis Document (RAD) defines the expected behavior, quality constraints, and analysis models of
CallLens using the course RAD structure [1] and the use case format given in the course examples [2]. The development context
is as follows. There is no external client; the problem statement is the manual call-review practice described in Section 2 together
with the project proposal submitted to the course on 2 October 2026. Existing commercial systems that address a related problem
are discussed in Section 2 [11], [12]. The requirements describe intended behavior; they are not evidence that implementation or
testing has already been completed.
1.1. Purpose of the System
The purpose of CallLens is to support company quality reviewers who listen to customer service recordings and evaluate
representatives against company-defined criteria. Automatic transcription and initial evaluation aim to reduce routine preparation
work, such as repeated listening and locating the relevant part of a conversation, while preserving human review of the resulting
answers, explanations, and supporting conversation excerpts.
A reviewer can inspect the original recording, check the transcript, correct speaker roles and evaluation answers, add general
notes, and examine the performance of each representative. CallLens does not make employment or disciplinary decisions; it
supports the reviewer's judgment.
The system aims to support UN Sustainable Development Goal 8 (Decent Work and Economic Growth), in particular
Target 8.2 (higher economic productivity through technological upgrading and innovation) [4], [5]. The detailed justification, the
beneficiaries, and the possible adverse effects are given in Section 3.3 (Other Constraints – Sustainable Development Goals
(SDG) Alignment).
1.2. Scope of the System
The scope of the prototype is defined by the following lists. Anything that is not listed as within scope is outside the scope of this
project.
Within the scope of the project
Supported input: Turkish customer service recordings in MP3 or WAV format, with two to four speaker labels, exactly
one Representative role after assignment, and a duration of up to ten minutes per recording. The reviewer may submit
multiple supported files in one upload action; each accepted file becomes its own call and is processed under the
single active-task rule. Representative and call date are entered together with the recording.
Access and data isolation: email/password sign-in and sign-out for accounts provisioned by the project team; company-
specific reviewer access. Each reviewer account belongs to exactly one company, and all reviewers of a company have the
same application permissions. Recordings, transcripts, questions, results, decisions, notes, and performance information of
one company must remain isolated from all other companies.
CallLens RAD Document
Page 1


Processing: background processing of accepted calls with speaker diarization, Turkish transcription, establishment and
reviewer correction of the customer/representative roles, and automatic Yes/No evaluation with an explanation, supporting
evidence, and an uncertainty flag. One processing task is active across the application at a time; additional accepted tasks
wait. A failed task can be retried from the saved call.
Review: provisional and final scores (BR-03); reviewer confirmation or correction of answers (the original AI answer is always
preserved); optional knockout flags on questions and supplementary AI signals (sentiment, escalation risk, knockout failure) for
dashboard review without altering BR-03 scoring; general call notes; representative performance charts.
Data management: persistent storage of all records and call deletion with removal of all associated content.
Role change rule: changing the speaker roles removes the previous evaluation and all associated answer decisions and
triggers reevaluation with the retained questions. The audio, the transcript text, and the general notes remain.
Outside the scope of the project
Live call monitoring; multilingual processing; recordings with more than four speakers; a mobile-specific
interface; standalone sentiment-analysis products; CRM integration; model training; direct transcript editing; deletion of evaluation questions;
employment or disciplinary decision-making; a public third-party API (except the token-limited customer satisfaction page at
/csat/:token for optional CSAT votes); public self-registration; an end-user company/account
administration module; differentiated reviewer permission levels; automatic
retention expiry; and an application-level backup restoration feature. CallLens supports reviewer judgment; it does not guarantee
error-free results and is not certified for legal or production use.
Decisions deferred to design
Final implementation technologies and service providers are not fixed; free or low-cost options are preferred (NFR-16). The
upload size limit and the end-to-end processing-time target are stated as initial targets in NFR-08 and NFR-10 and will be
confirmed or revised after service selection and measurement.
1.3. Objectives and Success Criteria of the Project
The objective of the project is a working web application that integrates call upload, Turkish speech processing, question-based
evaluation, persistent company-specific records, and reviewer interaction. The project is considered successfully completed when
all of the following observable criteria are met. The criteria deliberately avoid an unmeasured accuracy percentage or an
unproven productivity claim.
1. Access control. A reviewer can sign in and out and can access only the company associated with the account. Cross-company
requests for records, audio, corrections, notes, charts, and deletion are denied.
2. Upload and transcription. A supported recording can be uploaded with representative information and a call date. The
system supplies a speaker-labeled Turkish transcript and routes unresolved roles to reviewer attention.
3. Questions. A company can add and edit positively worded, equally weighted questions. Calls retain the question text and
versions used, so later edits do not change earlier evaluations.
4. Complete evaluation. For each retained question, the system presents an AI answer or an unresolved result, an explanation,
the relevant available evidence, and any review reason. No question result is silently omitted.
5. Scoring. Scores match the documented Yes/No calculation (Section 3.2, BR-03) for every manually calculated sample call.
Provisional results are clearly labeled; no answered question produces no score; only current Final evaluations enter
performance calculations.
6. Review. A reviewer can confirm or correct an answer while the original AI result is retained, and can add a general note
separately. A role change removes the outdated evaluation data and initiates reevaluation without restoring old corrections.
7. Background processing and retry. Processing runs in the background with visible states and a controlled retry from the
saved call. Saved records persist across sessions, and a retry does not create a duplicate call.
CallLens RAD Document
Page 2


8. Deletion. A confirmed call deletion removes all associated stored content and the call's performance contribution. Late
processing responses cannot recreate a deleted call or replace the results for corrected roles.
9. Operational targets. A supported ten-minute recording is accepted within the upload limit of NFR-08 and reaches a saved
evaluation within the processing-time target of NFR-10, or the measured deviation is documented and justified.
10. Demonstrability. All use cases (UC-01 to UC-10) and all scenarios (SC-01 to SC-11) can be demonstrated on the delivered
application. Functional, integration, and nonfunctional checks record the actual outcomes and observed limitations, and the
setup instructions describe the delivered configuration.
1.4. Definitions, Acronyms, and Abbreviations
RAD: Requirements Analysis Document; the specification of system requirements and analysis models.
SDD: System Design Document; the later document describing the selected design and implementation structure.
AI: Artificial intelligence; here, ready-made speech and language-model capabilities used by the application.
LLM: Large language model; used to interpret a transcript against the retained company questions.
ASR: Automatic speech recognition; conversion of speech into text.
API: Application programming interface; the mechanism used for communication between the backend and external services.
Speaker diarization: Identification of which speaker produced each segment of a recording. It does not by itself establish the
customer/representative roles.
Transcript: The text of a call organized into speaker-labeled speech segments.
Reviewer: The authenticated company user who examines and, where necessary, corrects evaluations.
Representative: The customer service employee whose calls are evaluated; not an application actor in the current scope.
Evaluation item: The result for one retained question, including its AI answer, explanation, evidence, review reason, and
optional reviewer decision.
Provisional score: A score computed from the currently answered questions while unresolved answers or review items remain.
Final score: A score of an evaluation in which all question results and review items have been resolved.
Question snapshot: The question identifiers, texts, and versions retained for a call, independent of later edits.
UC / SC: Use case identifier / scenario identifier.
FR / NFR / BR: Functional requirement / nonfunctional requirement / business rule identifier.
1.5. Overview
The remainder of this RAD is organized as follows. Section 2 describes the current manual call-quality evaluation process and
existing commercial solutions. Section 3 specifies the proposed system: Section 3.1 gives the functional overview, the actors, and
the complex-system architecture; Section 3.2 lists the functional requirements, business rules, use cases, and scenarios; Section
3.3 states the nonfunctional requirements, other constraints, and the SDG alignment; Section 3.4 presents the use case, object, and
dynamic models and the user interface navigation and mock-ups. Section 4 presents the risks and alternative plans and the project
plan with its work packages. Section 5 is the glossary of domain terms, and Section 6 lists the references.
2. Current System
CallLens does not replace a software system; it replaces a manual process. A quality reviewer listens to a recorded call, identifies
the behavior of the customer service representative, and answers the questions of the company's evaluation form. The reviewer
then calculates or records the resulting score and adds comments where necessary. The questions and scoring practices depend on
the company.
CallLens RAD Document
Page 3


Reviewing recordings one by one requires time and attention, particularly when calls last several minutes and the evaluation form
contains many criteria. Repeated listening and searching for the relevant evidence increase the reviewer's workload. Different
reviewers may interpret the same conversation or criterion differently, which affects consistency. These observations motivate the
proposed system; they are not measured findings from a study of a specific company.
Commercial contact-center quality-management and speech-analytics products also exist. For example, the Turkish vendor Sestek
offers automated call scoring that allows a contact center to evaluate every call instead of a small sample [11], and OpenText
Qfiniti AutoScore uses speech analytics to score recorded calls automatically and to answer evaluation-form questions [12].
These products show that the problem is real and that automatic scoring is considered useful. From the point of view of the target
users of this project, their weaknesses are the following: they are enterprise platforms that are deployed together with a contact-
center infrastructure (for example, AutoScore requires the Qfiniti platform and speech analytics [12]); they rely on vendor-
defined models or word lists rather than on questions that a small company writes itself and phrases in natural language; and their
vendor material states that automatic scoring supplements rather than replaces manual QA [12]. The team has not surveyed prices
or measured the Turkish accuracy of these products, and CallLens does not claim to outperform them.
Manual review also provides human understanding of conversational context and remains valuable when speech, roles, or
evaluation evidence are ambiguous. CallLens therefore supports this process by preparing transcripts and initial question results,
presenting explanations and conversation excerpts, and allowing reviewer correction. It does not replace the reviewer's
responsibility for checking important or uncertain results. Its distinguishing features are company-defined natural-language
Yes/No questions, a Turkish-language workflow, evidence-backed answers with explicit uncertainty handling, and representative-
level performance views derived only from reviewer-resolved evaluations.
3. Proposed System
This section contains the details of the proposed CallLens system: the results of the domain analysis, the requirements elicitation
and analysis outcomes, the requirements, the use cases and scenarios, the nonfunctional requirements, and the analysis models.
3.1. Overview
CallLens is a web-based system used by company quality reviewers. The primary actor is the Company Reviewer, who signs in,
manages the company's evaluation questions, uploads and inspects calls, corrects speaker roles and evaluation answers, adds
notes, views representative performance, and deletes calls. Representatives and customers are the speakers in the recordings and
are affected stakeholders; they do not use the application in the current scope. Table 1 lists the stakeholders and actors.
Table 1. Stakeholders and actors
Stakeholder / Actor
Type
Interest or role
Company Reviewer
Primary actor
Uses all application functions for the reviewer's own company; makes the final
judgment on every evaluation.
External Speech-
Processing Service
Secondary actor
(system)
Runs diarization and transcription (Groq Whisper API with local mlx-whisper fallback, local pyannote) and returns
speaker-labeled Turkish transcript segments (UC-04).
External Language-Model
Service
Secondary actor
(system)
Interprets the transcript to propose speaker roles and returns an answer,
explanation, and evidence for each retained question (UC-04, UC-06).
Representative
Stakeholder (not an
actor)
The employee whose calls are evaluated; affected by scores and performance
views.
Customer
Stakeholder (not an
actor)
The second speaker in a recording; the recording and transcript contain the
customer's speech.
Company (quality
management)
Stakeholder
Defines the evaluation questions and uses the results for feedback and quality
monitoring.
CallLens RAD Document
Page 4


Project team and supervisor
Stakeholder
Develop the system, provision the initial accounts, and review the project.
Complex system requirement. The user interface of CallLens is a web interface for desktop browsers. The system consists of
the following interacting components, which satisfy the course's complex-system requirement (at least two interacting
components) [1]:
Web services: a backend web service that authenticates reviewers, enforces company authorization, coordinates background
processing, and applies the scoring and performance rules.
API integration: the backend consumes external speech APIs (Groq OpenAI-compatible Whisper) with local mlx-whisper
fallback and local pyannote diarization, and an external language-model service through their APIs.
Machine learning subsystems: speaker diarization, speech recognition, and the language model are ready-made machine-
learning components used for transcription, role interpretation, and question-based evaluation. Model training is outside the
scope.
Database integration: a persistent store retains companies, accounts, questions, calls, transcripts, evaluations, decisions, and
notes; call audio is retained on the development machine under backend/storage/audio/ (see SDD) to limit Firebase Spark cost.
The components interact as follows. The web interface sends the reviewer's requests to the backend web service. The backend
validates each request and the reviewer's company, stores the accepted call, audio, and question snapshot in persistent storage,
and places the call in a background queue. The background task runs diarization and transcription (Groq Whisper API and/or local
mlx-whisper, with local pyannote) and stores the returned transcript. It then sends the transcript, the established roles, and the retained questions to the language-
model service and validates and stores the returned results. The backend calculates the scores and serves the stored results to the
interface. Service products, frameworks, and the storage technology remain design decisions to be documented in the SDD.
Elicitation and analysis outcomes. The requirements were derived from four sources: the manual review problem and its
limitations (Section 2); the existing commercial approaches [11], [12]; the course RAD and use case instructions [1], [2]; and the
team's decisions about the prototype's scope and observable behavior, which are reviewed in the planned weekly supervisor
meetings. They are not attributed to interviews with an external company. The analysis resulted in ten use cases, eleven scenarios,
sixteen functional requirements, eight business rules, and twenty-three nonfunctional requirements. Company A and Company B
in the scenarios are illustrative organizations used to describe data isolation.
3.2. Requirements
The functional requirements in Table 2 describe the observable behavior of CallLens. Authentication and company authorization
apply to every protected operation. Questions, retained versions, role corrections, scoring, and performance calculations follow
the business rules BR-01 to BR-08 given below in all use cases, scenarios, and models.
Table 2. Functional requirements
ID and name
Requirement
Related
use cases
FR-01
Authentication
The system shall support email/password sign-in and sign-out for provisioned reviewer accounts.
UC-01,
UC-02
FR-02 Company
access
Each account shall belong to exactly one company. The system shall restrict all protected data and
operations to that company. All reviewers of a company shall have the same application
permissions.
UC-01 to
UC-10
FR-03 Question
management
Reviewers shall add and edit company-specific, positively worded Yes/No questions. Yes shall
represent successful behavior, and all questions shall have equal weight. An optional knockout flag may mark
critical criteria for review signals; it does not change BR-03 score calculation.
UC-03
FR-04 Question
retention
When an upload is accepted, the call shall retain its evaluation question identifiers, texts, and
versions independently of any evaluation result. The retained set shall remain available before the
first evaluation, after a failed evaluation, and after an old evaluation is removed by a role
correction. Later question edits shall not alter it. Reevaluation shall use the same retained set.
Deleting the call shall remove its retained set.
UC-03,
UC-04,
UC-06
CallLens RAD Document
Page 5


FR-05
Individual
upload
The system shall accept supported MP3 or WAV recordings together with an active company representative and
a call date, and shall validate the input before any external processing. A submission may include multiple
files; each accepted file becomes one call. Each call shall reference one representative identified by a stable
company-specific identifier; names alone shall not determine identity. During upload, the reviewer shall select
an active representative provisioned on the Representatives screen. Identical identifiers in different companies
shall not link their records.
UC-04
FR-06
Speech
processing
The system shall obtain speaker-labeled Turkish transcript segments for supported recordings with two to four
distinct speaker labels and retain the recording and the transcript for review. If the returned segments contain
fewer than two or more than four speaker labels, the system shall not evaluate the call and shall report the call
as failed with an explanation. Evaluation proceeds only when roles assign exactly one Representative and the
remaining labeled speakers are Customers.
UC-04
FR-07
Speaker
roles
The system shall establish the customer and representative roles, or flag unresolved roles for reviewer
attention before any role-dependent evaluation proceeds.
UC-
04,
UC-06
FR-08
Automatic
evaluation
The system shall evaluate the retained questions using the representative's role in the transcript and shall
return a result for every question, with an explanation and the relevant available evidence.
UC-
04,
UC-06
FR-09
Review flags
Unresolved or uncertain results shall be visibly flagged with a reason. A flagged result shall require
reviewer confirmation or correction before the evaluation can be Final.
UC-
04,
UC-
05,
UC-07
Scoring and evaluation rules. The following business rules apply throughout this document.
BR-01 Effective answer. An answered question has an effective Yes or No answer. A reviewer decision takes precedence as the
effective answer without replacing the original AI answer. Without a reviewer decision, a definite AI Yes or No is the effective
answer. An unresolved AI answer without a reviewer decision is not answered.
BR-02 Provisional and Final status. An evaluation is Final only when every retained question has an effective Yes or No answer
and every review item is resolved. Otherwise it is Provisional. A definite Yes/No AI answer may still carry a review flag; the
evaluation stays Provisional until the reviewer resolves that flag.
BR-03 Score. score = (number of effective Yes answers / number of answered questions) × 100. Unresolved answers are
excluded from the denominator. If no question is answered, the score is unavailable. For example, four Yes and one No give 4 / 5
× 100 = 80. Three Yes, one No, and one unresolved give a Provisional 3 / 4 × 100 = 75. If the reviewer resolves the fifth answer
as Yes, the Final score becomes 4 / 5 × 100 = 80. These are illustrative calculations, not accuracy measurements.
BR-04 Original and current score. The original AI score is calculated from the original AI Yes/No answers; the current score is
calculated from the effective answers. The original score remains available for comparison after an answer correction.
BR-05 Role correction. A role correction is a different operation from an answer correction: it removes the previous evaluation
and its decisions and starts a new evaluation instead of preserving them as the current result.
BR-06 Performance eligibility and average. The eligible calls of a representative are the retained calls of the selected
representative and company that have a current Final evaluation and are neither deleted nor in the Deleting state. The average
final score is the sum of the current final scores of the eligible calls divided by the number of eligible calls. Each call has equal
weight, even if the retained question sets differ; answers of different calls are not pooled for this average.
BR-07 Criterion-level success. The criterion-level success is calculated separately for each question identifier and retained
version: the number of effective Yes answers divided by the number of effective Yes or No answers for that criterion in eligible
Final evaluations, multiplied by 100. A changed question version is not combined with an earlier version. If no eligible calls or
answers exist, the result is unavailable rather than zero.
CallLens RAD Document
Page 6


BR-08 Time view and rounding. The time-based view shows the current final score of each eligible call at its call date; calls on
the same date remain separate records. Derived calculations use unrounded values; displayed scores, averages, and percentages
are rounded to one decimal place. A call is excluded from all calculations as soon as a confirmed deletion begins and remains
excluded if the removal is incomplete.
FR-10 Scoring
The system shall calculate the score according to BR-03 from the current Yes/No answers. Unresolved
answers shall not count as answered. The score shall be unavailable when no question is answered. A
result shall remain Provisional until all question results and review items are resolved.
UC-04,
UC-05,
UC-07
FR-11
Reviewer
answers
Reviewers shall confirm or correct question answers. The system shall preserve the original AI
answers and the original AI score separately from the current reviewer-adjusted results and shall
recalculate the current score and status.
UC-05,
UC-07
FR-12 Role
correction
A confirmed role change shall delete the prior evaluation and all associated reviewer answer decisions,
exclude its score, and queue reevaluation using the corrected roles and the retained questions. The
audio, the transcript text, and the general notes shall remain.
UC-06
3.2.1. Use Cases
A use case is a complete description of how a user achieves a task. It is represented as a sequence of steps that begins with the
user's goal and ends when that goal is fulfilled; the steps alternate between user actions and system reactions [2]. The use cases
below follow the fields of the course use case examples [2]: name, primary and secondary actors, description, trigger,
preconditions (PRE), postconditions (POST), normal flow, alternative flows, exceptions, and priority. The normal flow is
numbered n.0, alternative flows n.1, n.2, ..., and exceptions n.0.E1, n.0.E2, ..., where n is the use case number; references such as
"(see 4.0.E1)" point to them. Alternative flows are successful executions; exceptions are failing executions. High priority denotes
behavior that is essential to the main evaluation and to the protected review workflow, and Medium priority denotes supporting
interaction. All protected flows require an authenticated session and company authorization. Within the system, "CallLens"
denotes the system under description.
Table 3. Use case UC-01: Sign In
Name: UC-01 Sign In
Primary Actor:
Company Reviewer
Secondary Actors:
None
Description:
A provisioned reviewer authenticates with email and password to obtain access to the call list of the reviewer's
company.
Trigger:
The reviewer requests access to CallLens.
Preconditions:
PRE-1. A reviewer account has been provisioned and is associated with exactly one company.
PRE-2. The reviewer is not signed in.
Postconditions:
POST-1. An authenticated session bound to the reviewer's company is established.
POST-2. The company call list is displayed.
Normal Flow:
1.0 Sign in
1. The reviewer opens the login page.
2. CallLens displays the email and password fields; the password is masked.
3. The reviewer enters the email and password and selects Sign In. (see 1.0.E1)
4. CallLens verifies the credentials and the account's company association, establishes the session, and displays
the company call list.
Alternative
Flows:
1.1 Direct access without a session
1. The reviewer requests a protected page without an active session.
2. CallLens redirects the reviewer to the login page and continues with step 2 of the normal flow.
Exceptions:
1.0.E1 Invalid or missing credentials
1. CallLens does not establish a session and displays a Turkish error message without granting access.
2. The reviewer corrects the entry and resubmits (return to step 3 of the normal flow).
Priority:
High
CallLens RAD Document
Page 7


Table 4. Use case UC-02: Sign Out
Name: UC-02 Sign Out
Primary Actor:
Company Reviewer
Secondary Actors:
None
Description:
The reviewer ends the authenticated session so that protected data is no longer accessible through it.
Trigger:
The reviewer selects Sign Out.
Preconditions:
PRE-1. The reviewer has an active session.
Postconditions:
POST-1. The session is ended.
POST-2. Protected data is no longer accessible through the ended session.
POST-3. The login page is displayed.
Normal Flow:
2.0 Sign out
1. The reviewer selects Sign Out on an authenticated screen.
2. CallLens ends the active session and displays the login page.
Alternative
Flows:
None.
Exceptions:
2.0.E1 Protected request after sign-out
1. CallLens rejects the request and requires the reviewer to sign in (see UC-01). A previously viewed page does
not provide renewed protected access.
Priority:
Medium
Table 5. Use case UC-03: Manage Evaluation Questions
Name: UC-03 Manage Evaluation Questions
Primary Actor:
Company Reviewer
Secondary Actors:
None
Description:
The reviewer adds or edits the company's positively worded Yes/No evaluation questions. Positive wording is
supported by interface guidance; it is not detected automatically. Questions cannot be deleted.
Trigger:
The reviewer opens Questions.
Preconditions:
PRE-1. The reviewer is authenticated and authorized for the company.
Postconditions:
POST-1. A valid new question, or a new version of an edited question, is saved as a current company question.
POST-2. The questions retained by existing calls remain unchanged.
Normal Flow:
3.0 Add or edit a question
1. The reviewer opens the question management screen.
2. CallLens displays the current company questions and the guidance that Yes must represent successful behavior
and that all questions have equal weight.
3. The reviewer chooses Add or Edit and enters a positively worded Yes/No question. (see 3.0.E1)
4. CallLens validates the entry and presents the Save and Cancel controls.
5. The reviewer saves the question.
6. CallLens stores the new question or the new version of the edited question and displays the updated list of
current questions.
Alternative
Flows:
3.1 Cancel an unsaved change
1. The reviewer selects Cancel at step 4 or 5 of the normal flow.
2. CallLens discards the entry and displays the existing questions unchanged.
Exceptions:
3.0.E1 Blank question
1. CallLens does not save the entry and explains what must be corrected.
2a. If the reviewer corrects the entry, then return to step 3 of the normal flow.
2b. Else if the reviewer cancels, then continue with 3.1.
3 0 E2 U
th
i
d
ti
CallLens RAD Document
Page 8


Table 6. Use case UC-04: Upload and Automatically Evaluate a Call
Name: UC-04 Upload and Automatically Evaluate a Call
Primary Actor:
Company Reviewer
Secondary Actors:
External Speech-Processing Service; External Language-
Model Service
Description:
The reviewer uploads one supported recording with representative information and a call date. CallLens accepts it
immediately, processes it in the background (diarization, transcription, role establishment, evaluation of the
retained questions), and makes the saved results available for review.
Trigger:
The reviewer selects Upload Call.
Preconditions:
PRE-1. The reviewer is authenticated and authorized for the company.
PRE-2. At least one company evaluation question exists.
(A valid recording is not a precondition: recording eligibility is checked during input validation.)
Postconditions:
POST-1. On acceptance, the company call, audio, representative link, call date, and the retained question
identifiers, texts, and versions are saved, and processing is queued.
POST-2. The call detail is immediately accessible with its current Pending or ongoing status.
POST-3. After successful background processing, the validated transcript, roles, and evaluation are saved; the
evaluation is Final or Provisional according to BR-02.
POST-4. For rejected input, no call is saved and no external processing is requested.
Normal Flow:
4.0 Upload and evaluate a single call
1. The reviewer selects Upload Call.
2. CallLens displays the upload form with the recording limits, multi-file selection, the selector of active company
representatives (managed on the Representatives screen), and a call date field.
3. The reviewer selects one or more recordings, selects an active representative, enters the call date, and submits
the form. (see 4.0.E1)
4. CallLens validates the input, resolves the representative within the authenticated company, saves the call and
the recording together with the retained question set, queues the processing, acknowledges the acceptance
immediately, and displays the call detail with its Pending or ongoing status. It does not keep the request open until
the evaluation finishes.
5. When the application-wide processing slot is available (see 4.1), CallLens runs the speech-processing pipeline,
which returns speaker-labeled Turkish transcript segments. (see 4.0.E2)
6. CallLens validates and saves the transcript and establishes the speaker roles. (see 4.2)
7. CallLens sends the transcript, the roles, and the retained questions to the External Language-Model Service,
which returns an answer, an explanation, and evidence for each question. (see 4.0.E2)
8. CallLens validates and saves the evaluation, calculates the score, and sets the status to Final or Provisional. (see
4.3) Navigating to another page does not stop this background work.
9. The reviewer opens or refreshes the accepted call.
10. CallLens displays the saved recording, transcript, evaluation, and the processing or review status.
Alternative
Flows:
4.1 Waiting for the processing slot
1. At step 5, another task is active. CallLens keeps the call in the Pending status until the slot is available and then
continues with step 5.
4.2 Unresolved speaker roles
1. At step 6, the roles cannot be established. CallLens saves the transcript, marks the call as Role Review with the
reason, releases the processing slot, and neither evaluates the call nor shows a score.
2. The reviewer assigns the roles (UC-06). CallLens queues the first evaluation and continues with step 7.
4.3 Unresolved or flagged answers
1. At step 8, one or more question results are unresolved or flagged. CallLens saves a Provisional evaluation with
the review reasons and labels the score, if any, as provisional.
2. The reviewer resolves the items (UC-07).
4.4 Retry after a processing failure
1. The reviewer opens the failed call and selects Retry.
2. CallLens queues the same call, reuses the valid saved intermediate results, and continues with the first
incomplete step (5 or 7).
Exceptions:
4.0.E1 Invalid upload
1. For an unsupported, unreadable, over-limit, or incomplete upload, CallLens rejects the submission with an
CallLens RAD Document
Page 9


Table 7. Use case UC-05: Review a Call and Its Evaluation Results
Name: UC-05 Review a Call and Its Evaluation Results
Primary Actor:
Company Reviewer
Secondary Actors:
None
Description:
The reviewer inspects the saved call: its audio, transcript, speaker roles, and the evaluation results with
explanations, supporting excerpts, and status.
Trigger:
The reviewer selects a call from the company list.
Preconditions:
PRE-1. The reviewer is authenticated and authorized for the company.
PRE-2. The call exists and is neither deleted nor in the Deleting state.
Postconditions:
POST-1. The reviewer can inspect all available information of the call.
POST-2. Opening the call does not change any answer or score.
Normal Flow:
5.0 Review a saved call
1. The reviewer selects a saved call.
2. CallLens displays the call metadata, the processing status, and the available audio, roles, transcript, and
evaluation.
3. The reviewer plays the audio and inspects the question results and the supporting excerpts. (see 5.0.E2)
4. CallLens presents the original AI answers, the effective answers, the explanations, the review reasons, and the
Provisional or Final status distinctly.
Alternative
Flows:
5.1 Call not completely processed
1. For a Pending, ongoing, Role Review, or Failed call, CallLens shows the available saved information and the
relevant controls (for example role assignment or Retry) instead of a completed evaluation. It does not fabricate
results.
Exceptions:
5.0.E1 Call not available
1. For a missing, deleted, Deleting, or unauthorized call, CallLens does not expose the call detail and informs the
reviewer that the call is not available.
5.0.E2 Audio retrieval failure
1. CallLens displays an error. The evaluation data is not treated as changed.
Priority:
High
Table 8. Use case UC-06: Correct Speaker Roles
Name: UC-06 Correct Speaker Roles
Primary Actor:
Company Reviewer
Secondary Actors:
External Language-Model Service
Description:
The reviewer assigns or corrects the customer and representative roles of the speakers. A confirmed change
removes the previous evaluation and all answer decisions and starts a new evaluation with the corrected roles.
Trigger:
The reviewer requests role correction on a call.
Preconditions:
PRE-1. The reviewer is authenticated and authorized for the call.
PRE-2. A saved speaker-labeled transcript exists.
PRE-3. The call is neither deleted nor in the Deleting state.
Postconditions:
POST-1. After confirmation, the corrected roles are retained and the role revision is advanced.
POST-2. The prior evaluation and all answer decisions are removed, and the old score no longer contributes to
performance.
POST-3. Reevaluation is queued; the audio, transcript text, retained question set, and general notes remain.
Normal Flow:
6.0 Correct the roles
1. The reviewer opens role correction from the call detail.
2. CallLens displays the current or unresolved speaker roles and, if a previous evaluation exists, the evaluation
data that will be deleted.
3. The reviewer assigns one Customer and one Representative role and confirms. (see 6.0.E1)
CallLens RAD Document
Page 10


Table 9. Use case UC-07: Correct Evaluation Answers
Name: UC-07 Correct Evaluation Answers
Primary Actor:
Company Reviewer
Secondary Actors:
None
Description:
The reviewer confirms or corrects the Yes/No answer of an evaluation item. The original AI answer is preserved,
and the effective answer, score, and status are recalculated.
Trigger:
The reviewer chooses to confirm or correct a question result.
Preconditions:
PRE-1. The reviewer is authenticated and authorized for the company.
PRE-2. A current evaluation item exists for the call's current role revision.
Postconditions:
POST-1. The reviewer's decision is saved and the original AI result is preserved.
POST-2. The effective answer, the current score, and the review status are recalculated.
Normal Flow:
7.0 Confirm or correct an answer
1. The reviewer selects a question result on the call detail.
2. CallLens displays the retained question, the original AI answer, the explanation, the available evidence, and
the current review status.
3. The reviewer checks the recording and transcript and selects Yes or No.
4. CallLens presents the Save and Cancel controls.
5. The reviewer saves the decision. (see 7.0.E1)
6. CallLens stores the reviewer decision, resolves the review need of that item, recalculates the score and the
Final or Provisional status, and displays the updated call detail.
Alternative
Flows:
7.1 Confirmation of the AI answer
1. The reviewer selects the same answer as the AI. This resolves the flag without changing the answer value.
7.2 Cancellation
1. The reviewer cancels. The saved result remains unchanged.
7.3 Other unresolved items
1. Other unresolved items keep the evaluation Provisional after step 6.
Exceptions:
7.0.E1 Failed save
1. CallLens does not display success and keeps the saved result unchanged.
7.0.E2 Outdated target
1. If the call is deleted or in the Deleting state, the evaluation has been replaced, or the role revision is outdated,
CallLens does not apply the decision to the current evaluation and informs the reviewer.
7.0.E3 Unauthorized decision
1. CallLens denies a decision for a call or evaluation item of another company.
Priority:
High
Table 10. Use case UC-08: Add a Manual Note
Name: UC-08 Add a Manual Note
Primary Actor:
Company Reviewer
Secondary Actors:
None
Description:
The reviewer adds a general, call-level note to a call. Notes are independent of answer decisions.
Trigger:
The reviewer opens the general notes of a call.
Preconditions:
PRE-1. The reviewer is authenticated and authorized for the company.
PRE-2. The call is retained and is neither deleted nor in the Deleting state.
Postconditions:
POST-1. The note is saved with its author and creation time.
POST-2. Evaluation answers and scores are unchanged.
Normal Flow:
8.0 Add a note
1. The reviewer opens the notes on the call detail.
2. CallLens displays the saved notes and a text entry control.
CallLens RAD Document
Page 11


Table 11. Use case UC-09: View Representative Performance
Name: UC-09 View Representative Performance
Primary Actor:
Company Reviewer
Secondary Actors:
None
Description:
The reviewer views the performance of a company representative: the average final score, the scores over call
dates, and the criterion-level success, calculated only from eligible current Final evaluations.
Trigger:
The reviewer opens Performance.
Preconditions:
PRE-1. The reviewer is authenticated and authorized for the company.
Postconditions:
POST-1. The reviewer sees performance information calculated only from the company's eligible current Final
evaluations, or an explanatory empty state.
POST-2. Provisional, Pending, ongoing, Role Review, Failed, deleted, Deleting, and invalidated evaluations or
calls are excluded.
Normal Flow:
9.0 View performance
1. The reviewer opens the performance screen.
2. CallLens presents the selection of the company's representatives.
3. The reviewer selects a representative. (see 9.0.E1)
4. CallLens displays the arithmetic mean of the eligible calls' current final scores, the individual call scores over
call dates, and the criterion-level Yes percentages based on effective answers. The calculations and the rounding
follow BR-06 to BR-08, and different question identifiers and versions remain distinguishable.
Alternative
Flows:
9.1 No eligible data
1. If no eligible Final evaluation exists, CallLens displays that no performance data is available, not a zero score.
9.2 Changed inputs
1. After a reviewer correction of a Final result, a role reset, or a call deletion, the next display reflects the updated
eligible inputs.
Exceptions:
9.0.E1 Another company's data
1. CallLens denies requests for another company's representative or performance data.
Priority:
High
Table 12. Use case UC-10: Delete a Call
Name: UC-10 Delete a Call
Primary Actor:
Company Reviewer
Secondary Actors:
None
Description:
The reviewer permanently deletes a call and all of its associated content. Deletion is also possible while the call
is being processed.
Trigger:
The reviewer selects Delete Call.
Preconditions:
PRE-1. The reviewer is authenticated and authorized for the company.
PRE-2. The call is retained, including a call whose processing is ongoing, or is in the Deleting state because of
an earlier incomplete deletion.
Postconditions:
POST-1. After confirmation, normal call access is blocked, outstanding tasks are invalidated, and the call is
excluded from performance.
POST-2. On complete removal, the call and all associated content are deleted.
POST-3. On incomplete removal, the call stays inaccessible and excluded in the Deleting state until the deletion
is completed. Late responses cannot recreate the call.
Normal Flow:
10.0 Delete a call
1. The reviewer requests deletion on the call detail.
2. CallLens describes the call, audio, transcript, retained question set, evaluation, answer decisions, and notes
that will be removed and presents explicit Confirm and Cancel controls.
3. The reviewer confirms.
CallLens RAD Document
Page 12


SC-01 Configure Company Questions
Instance of: UC-03, normal flow 3.0 (used twice: addition and edit).
Participating actors: a Company A reviewer.
Flow of events:
1. The reviewer opens Questions.
2. CallLens displays the question list and the guidance that Yes represents successful behavior.
3. The reviewer adds five positively worded Yes/No questions and saves each of them.
4. CallLens stores them as the current question set of Company A.
5. Later, the reviewer edits one of the questions and saves it.
6. CallLens stores the new version of that question for subsequent calls; the question sets retained by earlier calls are not changed.
Expected result: The current question list of Company A is updated. Previous call evaluations remain unchanged.
SC-02 Successfully Process and Review a Call
Instance of: UC-04, normal flow 4.0; continued by UC-05 (5.0) and UC-09 (9.0).
Participating actors: a Company A reviewer; the External Speech-Processing Service; the External Language-Model Service.
Flow of events:
1. The reviewer submits a supported recording with Representative 01 and a call date.
2. CallLens accepts the call, retains five questions, and queues the processing.
3. CallLens obtains the transcript and the roles and saves four Yes answers and one No answer with explanations and available
evidence. No review item remains.
4. The reviewer opens the call and inspects the recording, the transcript, and the evaluation.
5. The reviewer opens Performance and selects Representative 01.
Expected result: The Final score is 4 / 5 × 100 = 80. The recording and the evaluation can be inspected, and the current final score
is eligible for the performance calculations.
SC-03 Resolve an Uncertain Evaluation
Instance of: UC-07, normal flow 7.0, after UC-04 alternative flow 4.3.
Participating actors: a Company A reviewer.
Flow of events:
1. A call has three Yes answers, one No answer, and one unresolved question. CallLens shows a Provisional score of 75 and an
explanatory review flag.
2. The reviewer opens the call, listens to the relevant part of the recording, and selects the unresolved question.
3. The reviewer selects Yes and saves the decision.
4. CallLens stores the decision, recalculates the score, and sets the evaluation to Final.
Expected result: Before the correction, the calculation is 3 / 4 × 100 = 75 and the result is excluded from the performance. After
the correction, the current Final score is 4 / 5 × 100 = 80. The original AI result remains visible. If no question had been
answered, no provisional number would have been displayed.
SC-04 Correct an Incorrect Speaker Assignment
Instance of: UC-06, normal flow 6.0.
Participating actors: a Company A reviewer; the External Language-Model Service.
Flow of events:
1. The reviewer notices on the call detail that the customer and representative roles were reversed. A previous evaluation and
reviewer answer decisions exist.
2. The reviewer opens role correction and reads the deletion warning.
3. The reviewer assigns the correct roles and confirms.
4. CallLens removes the old evaluation and decisions, advances the role revision, and queues a reevaluation using the retained
questions and the existing transcript.
5. CallLens saves the new evaluation after successful validation.
Expected result: The audio, the transcript text, and the general notes remain. The old score no longer contributes to performance.
A late response for the old role revision cannot overwrite the corrected-role result. Had the reviewer cancelled the confirmation
(6.2), the call would be unchanged.
SC-05 Correct an Answer and Add a Note
Instance of: UC-07, normal flow 7.0, and UC-08, normal flow 8.0.
Participating actors: a Company A reviewer.
Flow of events:
1. A call has three Yes and two No answers and a score of 60.
2 The reviewer checks the recording and concludes that one AI No answer should be Yes
CallLens RAD Document
Page 13


SC-06 View Performance After Questions Change
Instance of: UC-09, normal flow 9.0, after UC-03.
Participating actors: a Company A reviewer.
Flow of events:
1. The reviewer edits a company question after earlier calls were evaluated.
2. A new call is uploaded and evaluated with the new question version.
3. The reviewer opens Performance, selects a representative, and examines the eligible Final calls.
Expected result: Earlier evaluations retain their original question versions. The criterion-level results distinguish the versions
instead of silently combining a changed question. Only current Final evaluations enter the average; an absence of eligible data is
shown as "no data".
SC-07 Reject an Invalid Upload
Instance of: UC-04, exception 4.0.E1.
Participating actors: a Company A reviewer.
Flow of events:
1. The reviewer opens Upload Call and selects an AAC recording.
2. The reviewer selects Representative 01, enters a call date, and submits the form.
3. CallLens checks the input and rejects the unsupported audio format, explaining that MP3 or WAV is required.
4. The reviewer selects a supported replacement file (return to step 3 of the normal flow).
Expected result: The unsupported file is not accepted as a call and no external processing request is sent. The reviewer receives a
Turkish validation message.
SC-08 Deny Cross-Company Access
Instance of: the authorization checks of UC-05 (5.0.E1), UC-07 (7.0.E3), UC-09 (9.0.E1), and UC-10 (10.0.E3).
Participating actors: a Company A reviewer (attempting access); Company B records.
Flow of events:
1. The reviewer requests a Company B call through a direct request instead of through navigation.
2. The reviewer attempts audio retrieval, an answer modification, performance access, and a deletion using Company B
identifiers.
3. CallLens determines the company from the authenticated account and checks authorization for every operation.
Expected result: Every unauthorized operation is denied. Company B's recording, transcript, questions, results, decisions, notes,
and performance remain unexposed and unchanged. Authorization is enforced for the protected operation itself, not only by
hiding interface controls (NFR-11).
SC-09 Delete a Call While Processing Is Ongoing
Instance of: UC-10, normal flow 10.0 with alternative flow 10.2 and exception 10.0.E2.
Participating actors: a Company A reviewer; the External Speech-Processing Service (delayed response).
Flow of events:
1. The reviewer opens an ongoing Company A call, selects Delete Call, and confirms the displayed warning.
2. CallLens blocks further access, invalidates the task, removes the associated stored content, and excludes any score.
3. The external service returns a delayed processing result.
4. CallLens discards the late result.
Expected result: Successful removal returns the reviewer to the company list. The late result cannot recreate the call. If the
removal were incomplete, CallLens would report a failure instead of success and keep the call inaccessible and excluded while
the deletion is completed.
SC-10 Retry Evaluation After a Processing Failure
Instance of: UC-04, alternative flow 4.4 (after exception 4.0.E2).
Participating actors: a Company A reviewer; the External Language-Model Service.
Flow of events:
1. The reviewer uploads a supported MP3 recording for Representative 01. The recording, the retained questions, the transcript,
and the roles are saved, but the language-model evaluation request fails; the call is Failed.
2. The reviewer opens the failed call and selects Retry.
3. CallLens queues the evaluation again using the saved transcript, roles, and question set, and shows the call as Pending or
ongoing.
4. The retry succeeds and all question results are resolved.
Expected result: The same call is retained without a duplicate call and without repeated transcription. A Final result is shown only
after successful validation and saving. A processing failure is distinguishable from a valid evaluation that contains unresolved
answers
CallLens RAD Document
Page 14


SC-11 Establish Initially Unresolved Speaker Roles
Instance of: UC-04, alternative flow 4.2, continued by UC-06, alternative flow 6.1.
Participating actors: a Company A reviewer; the External Language-Model Service.
Flow of events:
1. A supported Company A recording is transcribed with the labels Speaker 1 and Speaker 2, but CallLens cannot establish their
roles and marks the call as Role Review.
2. The reviewer opens the call and listens to the recording.
3. The reviewer opens role correction and assigns Speaker 1 as Representative and Speaker 2 as Customer, then confirms.
4. CallLens queues the first evaluation using the retained questions and the existing transcript.
Expected result: Before the confirmation, CallLens shows the role-review reason and no score; the role-dependent evaluation
does not proceed with assumed roles. No previous evaluation or answer decision is presumed to exist. After the confirmation,
CallLens reuses the transcript and presents the validated evaluation when the processing succeeds.
3.3. Nonfunctional Requirements
The following requirements define the quality attributes and constraints of CallLens that are relevant to a system of this kind.
They apply to the supported prototype scope: Turkish customer service recordings with two to four speaker labels, up to ten minutes
each, in MP3 or WAV format (multiple files per upload submission allowed). Programmatic external interfaces are considered, but there is no requirement for a public
API. Numerical values marked as "initial target" are planning values that are confirmed or revised after service selection and
measurement; any revision is documented in the SDD and the final project documentation.
Usability
NFR-01 Language and Navigation. The end-user interface shall use Turkish labels, instructions, status messages, and error
messages. Reviewers shall be able to navigate between call records, evaluation questions, and performance information through
consistently labeled controls. The interface shall be verified on current stable desktop versions of Chrome and Safari at the time
of testing. A mobile-specific interface is outside the scope. Verification: the documented scenarios are completed in both
browsers.
NFR-02 Evaluation Clarity. The call detail page shall clearly distinguish original AI answers, reviewer-corrected answers,
unresolved items, and Provisional or Final scores. Review flags shall include explanatory text and shall not rely only on color or
an icon. Supporting excerpts shall be displayed with the corresponding question. Verification: inspection of the call detail for
Provisional, Final, and unresolved examples.
NFR-03 Guided and Destructive Actions. Question entry and editing forms shall explain that Yes must represent successful
behavior. Deleting a call and changing speaker roles shall require a confirmation that describes the data that will be removed.
Cancelling shall leave the existing data unchanged. Verification: SC-01, SC-04, SC-09.
Reliability
NFR-04 Consistent Evaluation State. An evaluation shall be treated as completed only after its required outputs have been
validated and saved. Missing question results shall not be silently omitted to produce a Final score. Invalid output or a failed
operation shall be distinguishable from an unresolved evaluation item. Verification: simulated malformed and incomplete service
responses.
NFR-05 Controlled Retry. After a processing failure, reviewers shall be able to retry from the saved call without uploading the
recording again. The system shall reuse successfully saved intermediate results where applicable. A retry shall not create a
duplicate call or multiple current evaluations for the same call. Invalid files must be corrected rather than retried unchanged.
Verification: SC-10.
NFR-06 Consistent Corrections and Deletion. A speaker-role change shall remove the previous evaluation and all associated
reviewer answer decisions and prevent its score from contributing to performance calculations. A confirmed deletion shall
immediately block normal call access and exclude the call from performance, including when the removal is incomplete. Results
of outdated processing tasks shall not overwrite corrected-role results or recreate deleted or Deleting calls. Incomplete reset or
deletion operations shall not be reported as successful. Verification: SC-04, SC-09, with delayed service responses.
CallLens RAD Document
Page 15


NFR-07 Persistence. Successfully saved records shall remain accessible across application sessions until they are deleted. Audio
shall use persistent storage instead of temporary runtime storage. Automatic retention expiry and an application-level backup
restoration feature are outside the initial scope; recovery from storage loss is not guaranteed by the prototype. Verification: sign
out, restart the application, and access saved calls.
Performance
NFR-08 Processing Capacity. The prototype shall support one active call-processing task at a time across the application.
Additional accepted tasks shall wait and display a Pending status. MP3 and WAV recordings of up to ten minutes shall be
supported. A maximum upload file size shall be enforced and communicated on the upload page; the initial target is 50 MB or the
limit of the selected processing and storage services, whichever is lower. Verification: two simultaneous uploads; upload of an
over-limit file.
NFR-09 Responsive Review. Call processing shall run in the background without blocking navigation, access to other saved
calls, or the inspection of existing evaluations. Reviewers shall be able to distinguish the pending, ongoing, completed, and
unsuccessful processing states. The call list, call detail (excluding audio loading), question, and performance pages shall be
displayed within 3 seconds (initial target) for a company with up to 100 saved calls. Verification: navigation during an ongoing
task; page-load measurements.
NFR-10 Processing Time. For supported recordings of ten minutes, the active processing time from the start of speech
processing to a saved evaluation shall not exceed 15 minutes (initial target) in at least 90% of recorded test runs. Queue waiting
time, active processing time, and the end-to-end time from upload acceptance to a saved evaluation shall be recorded separately,
together with the recording duration, the test environment, and the service configuration. Verification: timing measurements with
permitted sample calls of different durations (WP7).
Security
NFR-11 Enforced Company Isolation. Company authorization shall be checked for every protected data operation, including
direct record requests, audio retrieval, answer corrections, notes, charts, and deletion. The company of an operation shall be
determined from the authenticated account and shall not be trusted from a client-supplied company identifier. Verification: SC-08
with two company accounts.
NFR-12 Credentials and Transport. Password verification shall be delegated to the authentication service; the application shall
not store plaintext passwords. Service credentials shall be kept outside client-visible code and source control. The deployed web
application and the external service communication shall use HTTPS. Verification: configuration and repository inspection.
NFR-13 Limited Data Exposure. Processing requests shall include only the audio, transcript, and evaluation information
required for the requested task. Application logs shall not include passwords, service secrets, or complete recordings and
transcripts. Protected audio shall not be exposed through unrestricted public links. Verification: log inspection and an
unauthenticated request for an audio address.
Supportability
NFR-14 Maintainable Integration. Speech processing, language-model evaluation, scoring, and data access shall have separate
responsibilities. Service identifiers, credentials, and operational limits shall be configurable without changing the scoring rules or
the company-access logic. Final implementation technologies will be documented in the SDD. Verification: design review; a
service configuration change without code changes to the scoring logic.
NFR-15 Diagnostic Information. Failures shall be recorded with a call or task identifier, the processing stage, and an error
category sufficient to investigate the problem without exposing call content. User-facing messages shall explain the failed
operation without displaying internal credentials or technical stack traces. Verification: induced failures at each processing stage.
CallLens RAD Document
Page 16


Implementation
NFR-16 Technology and Cost Constraint. CallLens shall be implemented as a web application with a backend web service,
persistent storage, and external speech and language-model services accessed through their APIs (Section 3.1). The final
technologies and providers are not fixed. Free service quotas or low-cost options shall be preferred; storage and processing
choices shall be evaluated against the anticipated prototype usage, the service limits, and potential charges. Files shall be
validated before external processing, and identical active tasks shall not be submitted repeatedly. The project does not claim that
all selected services will remain free. Verification: service-selection record in the SDD; usage records during testing.
External Interface
NFR-17 Service Compatibility and Validation. External service responses shall be checked for the expected speaker labels, role
assignments, question results, and evidence fields before they are accepted. Service failures, timeouts, and malformed responses
shall produce controlled error states. The selected services must support the required Turkish processing and output structure.
CallLens does not provide a public API for third parties in the initial scope; this requirement concerns the backend
communication with the external services it consumes. Verification: contract checks with valid and malformed responses.
Packaging
NFR-18 Reproducible Setup. The delivered source code shall include instructions for installing dependencies, configuring
authentication and storage, supplying service credentials, provisioning the initial company accounts, and starting the application.
The required configuration variables and the supported input limits shall be documented without including real secrets.
Verification: setup in a clean environment by a team member who did not write the instructions.
Legal
NFR-19 Permitted Test Data. Test recordings shall be obtained from sources whose terms permit the intended use, including
processing through the selected external services. Public availability alone shall not be treated as permission. Sources and
relevant usage conditions shall be documented. Recordings without identifying personal information shall be preferred; team-
recorded example conversations may be used if suitable permitted samples cannot be obtained. Verification: a source and
permission record for every sample recording.
NFR-20 Deployment Conditions. Recorded calls contain personal data. Before real company recordings are processed, the
recording permissions, the requirements of the Turkish Personal Data Protection Law No. 6698 (KVKK) [13], the retention
arrangements, and the data-use terms of the external providers shall be reviewed for the intended deployment. The school
prototype shall not be presented as certified for production use or as having demonstrated full legal compliance.
Other constraints
The business, social, ethical, environmental, health, and safety aspects of CallLens are as follows. From a business perspective,
the prototype is intended for companies that evaluate call quality manually and have no dedicated speech-analytics platform; its
running cost is bounded by NFR-16. From an environmental perspective, AI services consume computing resources; the design
avoids duplicate requests and removes content on deletion (NFR-23). The system has no physical health or safety function. The
regulatory constraint that addresses the social concern of personal data protection is covered by NFR-19 and NFR-20.
NFR-21 Human Oversight and Evaluation Quality. AI outputs shall be presented as reviewable assessments, not as infallible
decisions. Unresolved answers and speaker roles shall require reviewer attention. Selected sample calls shall be manually
inspected for transcription errors, role-assignment errors, unsupported explanations, and disagreement with reviewer answers.
Observed limitations shall be documented; no untested accuracy percentage is promised. Verification: documented manual
inspection of selected sample calls (WP7).
CallLens RAD Document
Page 17


NFR-22 Social and Ethical Considerations. Incorrect scores could negatively affect representatives, and automation could
change the responsibilities of reviewers. Evidence excerpts, uncertainty flags, and correction controls shall support human
judgment. CallLens does not make employment or disciplinary decisions. Its intended role is to reduce routine review work and
to support feedback, not to guarantee fair employment outcomes.
NFR-23 Environmental and Operational Considerations. Processing shall avoid unnecessary duplicate requests. Deleting a
call shall remove its associated stored content. The project will discuss the resource demands of the external AI services without
claiming measured energy or carbon savings.
Sustainable Development Goals (SDG) Alignment
SDG 8 – Decent Work and Economic Growth (Target 8.2): Target 8.2 aims at higher levels of economic productivity through
diversification, technological upgrading, and innovation [5]. CallLens contributes through the technological upgrading of a labor-
intensive service activity, the quality review of customer calls. In UC-04, automatic transcription, role establishment, and
question-based initial evaluation replace the repeated listening and form completion of the manual process described in Section 2.
In UC-05 and UC-07, the reviewer checks explained answers and supporting excerpts and corrects them instead of starting from
nothing. In UC-09, the company obtains representative-level performance information that is derived only from reviewer-
resolved Final evaluations (BR-06), which supports evidence-based feedback to its customer service teams. The beneficiaries are
the company reviewers, the customer service representatives who receive more consistent feedback, and the companies that
evaluate calls. The contribution is indirect: productivity gains have not been measured, and the project does not claim an effect on
national economic indicators.
Possible negative impacts on this goal are the following. First, inaccurate scores could harm representatives, which is contrary to
the decent-work dimension of Goal 8; this is mitigated by uncertainty flags, evidence, reviewer correction, and the exclusion of
employment decisions (FR-09, FR-11, NFR-21, NFR-22). Second, automation could change or reduce review-related jobs;
CallLens keeps the reviewer responsible for the final result, and reviewer decisions always take precedence (BR-01). Third, the
external AI services consume computing resources; this is mitigated by avoiding duplicate processing and by the single active-
task constraint (NFR-08, NFR-16, NFR-23).
3.4. System Models
The analysis models of CallLens (the use case model, the object model, and the dynamic models) represent the user-level
concepts and behavior specified in Sections 3.1–3.3 [3]. They are not an assertion that the software has already been
implemented. UML notation is used for all diagrams [6]; the PlantUML documentation supported the diagram notation and the
screen-wireframe preparation [7]. All diagrams are also delivered in the Visual Paradigm project that accompanies this document,
and the mock-ups and navigation paths are also delivered as a navigable PDF.
3.4.1. Use Case Model
The use case model includes all ten use cases of Section 3.2.1. The Company Reviewer is the primary actor. The External
Speech-Processing Service participates in UC-04, and the External Language-Model Service participates in UC-04 and UC-06.
Representatives and customers are speakers in the recordings, not application actors. Every protected action requires an
authenticated and company-authorized session. Figure 1 shows the actors and the complete set of supported use cases.
Figure 1. CallLens use case model.
3.4.2. Object Model
CallLens RAD Document
Page 18


The object model is the analysis object model depicted with UML class diagrams. It is a visual dictionary of the domain concepts
discovered during requirements analysis, not a component architecture or a complete implementation class design. Figures 2 and
3 together form one analysis object model; classes that appear in both figures are reference views of the same concept.
Company owns the reviewer accounts, the representatives, the evaluation questions, and the calls within its access boundary. A
Representative has a stable company-specific identifier. A CallRecord retains the accepted question set independently of the
Evaluation and may have no evaluation while it is pending, failed, or awaiting role review. A Transcript contains speaker-labeled
SpeechSegments, and all segments with the same speaker label have the same role.
Figure 3. Analysis object model, part 2.
3.4.3. Dynamic Model
The dynamic model consists of two sequence diagrams and a call lifecycle state machine. The sequence diagrams cover the two
most complex interactions with external services (UC-04 and UC-06) and assign responsibilities to analysis objects; they are not
a backend component design. The state machine describes the behavior of a single CallRecord. References [8]–[10] provide
technical background on API-based language processing, speaker diarization, and speech recognition; their inclusion does not fix
a provider, model, or version for the implementation.
Upload acceptance precedes the background processing: the validation, the persistent creation of the call, and the retention of the
question identifiers, texts, and versions occur before the immediate acknowledgement. One processing task is active across the
application, and further accepted tasks wait. Unresolved speaker roles lead to Role Review without an evaluation or a score. Valid
question results are Provisional while any answer or required review remains unresolved, and Final only after all of them are
resolved.
A reviewer answer decision recalculates the effective results while the original AI output is preserved. A confirmed speaker-role
change instead advances the role revision, removes the previous evaluation and all its answer decisions, and immediately
excludes the old score; the audio, the transcript text, the retained question set, and the general notes remain. Reevaluation uses the
saved transcript and the retained questions, and a failed replacement does not restore the previous evaluation. The initial
assignment of unresolved roles permits a first evaluation without presuming that previous results exist.
The CallRecord lifecycle distinguishes the states Pending, Speech Processing, Role Review, Evaluating, Provisional, Final, and
Failed. A retry reuses valid saved intermediate data. A confirmed deletion moves the call to Deleting, blocks normal access,
invalidates outstanding tasks, and immediately removes its performance contribution. An incomplete removal remains in Deleting
with a retry; only a complete removal reaches Deleted. Late results for unavailable calls or outdated role revisions are discarded.
Figure 4 shows UC-04 from the validation and immediate acceptance through the background processing to the later review.
Figure 4. Upload and automatic evaluation sequence (part 1 of 3).
Figure 4. Upload and automatic evaluation sequence (part 2 of 3).
CallLens RAD Document
Page 19


Figure 4. Upload and automatic evaluation sequence (part 3 of 3).
Figure 5 shows UC-06 for the case in which an earlier evaluation and answer decisions exist, including the invalidation and the
queued replacement evaluation.
Figure 5. Speaker role correction sequence (part 1 of 3).
Figure 5. Speaker role correction sequence (part 2 of 3).
Figure 5. Speaker role correction sequence (part 3 of 3).
Figure 6 summarizes the processing, review, correction, retry, and safe-deletion transitions.
Figure 6. Call lifecycle state machine.
3.4.4. User Interface—Navigational Paths and Screen Mock-ups
The interface targets desktop browsers and uses Turkish labels, instructions, and error messages. Common navigation connects
the company calls, upload, the Representatives screen (active representative records), the evaluation questions, the
representative performance, and sign-out. The company of a user is determined from the authenticated account; there is no
company switching and no account administration.
The navigation model and the screen mock-ups below cover the reviewer workflows and their principal processing, review,
failure, and empty states. They are static requirements illustrations, not screenshots of a completed application. Record identifiers,
names, dates, durations, question texts, and scores are illustrative. Different figures may show successive states of the same call;
an unsaved selection does not change the saved answer or score. The mock-ups and the navigation paths are also submitted as a
navigable PDF.
Figure 7 shows the navigation within the company-authorized screens, the immediate upload acceptance, the corrections, the
CallLens RAD Document
Page 20


Figure 7. Reviewer navigation paths (part 1 of 3).
Figure 7. Reviewer navigation paths (part 2 of 3).
Figure 7. Reviewer navigation paths (part 3 of 3).
Figure 8 shows UC-01 with the email, the masked password, and a Turkish authentication error. On the initial entry, the error is
hidden; a valid sign-in opens the call list of the account's company.
Figure 8. Sign in with invalid credentials.
Figure 9 shows the shared menu, the individual upload entry, and the call detail actions. The states Pending, Processing, Role
Review, Provisional, Final, and Failed are visually distinct, and a missing score is not shown as zero.
Figure 10 shows the upload form with an AAC rejection (SC-07). The supported input is Turkish MP3/WAV with two to four
speaker labels (one Representative after assignment) and a duration of up to ten minutes per file; multiple files may be queued in
one submission. The reviewer selects an active representative from the company list. No rejected submission is saved or sent for
external processing.
CallLens RAD Document
Page 21


Figure 9. Company call list and processing states.
Figure 10. Individual upload with unsupported file validation.
Figure 11 shows UC-03 with the positive-wording guidance and the equal question weights. The edit of S-003 is unsaved; saving
retains the question identifier and advances its version. Existing calls retain their accepted question texts and versions. No
question-deletion feature is provided.
Figure 11. Company questions and an unsaved question edit.
Figure 12 shows C-003 before the reviewer correction. Three Yes answers, one No, and one unresolved answer produce 75.0. The
original and the effective results are separate, and the review reason accompanies the exclamation mark. The selected question
exposes the explanation and the evidence. General notes have an author and a time and do not alter the scoring.
Figure 12. Call detail with a provisional evaluation and general notes (part 1 of 3).
CallLens RAD Document
Page 22


Figure 12. Call detail with a provisional evaluation and general notes (part 2 of 3).
Figure 12. Call detail with a provisional evaluation and general notes (part 3 of 3).
Figure 13 shows an unsaved reversal correction for C-002 with the consequences stated before the confirmation. Its existing
evaluation and all answer decisions will be removed; the audio, the transcript, the retained questions, and the general notes
remain. Selecting roles or cancelling changes nothing.
Figure 13. Speaker role correction before confirmation.
Figure 14 shows an unsaved Yes selection for C-003/S-003. Its saved answer remains Unresolved and its score remains 75.0. A
successful save resolves the last outstanding item, gives four Yes and one No answers and a current Final score of 80.0, and
preserves the original AI answer and the original score of 75.0.
Figure 14. Answer confirmation or correction before saving.
CallLens RAD Document
Page 23


Figure 15 shows a later state after the C-003 decision has been saved. The illustrative eligible scores 60.0, 100.0, and 80.0 have
the arithmetic mean 80.0. Calls on the same date remain separate. The criterion results distinguish question versions; displayed
percentages are rounded to one decimal place.
Figure 15. Representative performance from eligible final evaluations.
Figure 16 shows the explicit UC-10 confirmation before C-005 is deleted. The warning identifies the content that will be removed
and the immediate effects on access and performance. Cancellation is available before the deletion starts.
Figure 16. Deletion confirmation for a processing call.
Figure 17 shows C-005 remaining in Deleting after an incomplete removal. It is inaccessible and excluded from performance.
Returning to the list does not cancel the deletion, and success is reported only after complete removal.
Figure 17. Incomplete deletion with access blocked and retry available.
CallLens RAD Document
Page 24


Figure 18 shows SC-10: the audio, the transcript, the roles, and the retained questions are saved, but no evaluation or score exists.
The retry queues the evaluation for the same call and neither repeats the successful transcription nor creates a duplicate call.
Figure 18. Evaluation failure with saved data and controlled retry.
Figure 19 shows SC-11 without assumed roles or a fabricated score. A valid assignment requires one Representative and one
Customer and applies to all segments of each speaker. The confirmation queues the first evaluation using the retained questions
and the saved transcript.
Figure 19. Initially unresolved speaker roles before a first evaluation.
Figure 20 shows zero eligible calls without treating the missing average as a zero score. In this illustrative later state, the old
evaluation of C-002 has been removed by a confirmed role change and a valid replacement is not yet available.
Figure 20. Representative performance with no eligible final data.
The screens use explanatory text in addition to status names or icons. A definite Yes/No AI answer may still require review. An
incomplete deletion is not a processing failure and does not allow normal call access. Question-level decisions, general notes, and
role changes remain distinct operations. Table 13 links the interface illustrations to the scenarios of Section 3.2.2. The company
boundaries shown in the navigation and the screen context do not themselves prove authorization: SC-08 and NFR-11 require
server-side denial of direct cross-company operations, including audio retrieval.
Table 13. Scenario coverage in the interface mock-ups
Scenario
Figures
Interface coverage
SC-01
11
Company question list, addition, editing, and retained-version guidance.
SC-02
9, 10, 12, 15
Upload and review controls, visible Final state, and eligible performance.
SC-03
12, 14, 15
Unresolved answer, explanatory flag, reviewer decision, and resulting performance.
SC-04
13, 20
Role-change warning, unsaved assignments, and exclusion of the previous result.
SC-05
12, 14
The answer decision form also corrects definite Yes/No answers; general notes remain separate.
SC-06
11, 15
Question versions remain identifiable and criterion results separate the versions.
SC-07
10
Unsupported AAC upload rejected with Turkish correction guidance.
SC-08
7, 9
Company-scoped navigation and record context.
SC-09
16, 17
Explicit deletion during processing and incomplete-removal retry.
CallLens RAD Document
Page 25


4. Other Analysis Elements
4.1. Risks and Alternatives
The following risks concern the implementation and validation of the agreed CallLens scope. The likelihood ratings are
preliminary qualitative estimates, not measured probabilities. The alternative plans preserve the company isolation, the reviewer
oversight, the scoring rules, and the supported input requirements. Table 14 presents the risks and the alternative plans.
Table 14. Risks and alternatives
Risk
Likelihood
Effect on the project
B Plan Summary
R1. Transcription errors or
uncertain speaker roles in
noisy or overlapping
speech
High
Incorrect transcript content or role
assignments may reduce the
evaluation reliability and require
additional review.
Compare suitable speech services using
permitted Turkish samples and adjust the
available service settings. Require reviewer
assignment of unresolved roles before
evaluation. Document the remaining
transcription limitations.
R2. Unsupported,
incomplete, or inconsistent
language-model results
Medium
Missing question results or
unsupported explanations may
prevent a valid evaluation or produce
misleading assessments.
Validate every retained question result before
saving. Reject malformed output through a
controlled failure state. Present uncertainty
reasons and evidence for reviewer confirmation
or correction while the original AI results are
preserved.
R3. External service
outages, quota restrictions,
or unexpected costs
Medium
Processing may fail, pause, or exceed
the prototype budget.
Prefer suitable low-cost services, monitor
usage, and avoid duplicate requests. Keep
failed calls available for a controlled retry using
saved intermediate data. If necessary, replace a
provider through the service integration layer
without changing the domain rules.
R4. Processing time or
upload limits are
unsuitable for supported
recordings
Medium
Long waits or service restrictions may
prevent reliable processing of
recordings of up to ten minutes.
Benchmark supported sample durations before
acceptance testing and confirm or revise the
targets of NFR-08 and NFR-10 from the
measurements. Optimize the processing or
select a suitable service while keeping
background navigation and the single active-
task constraint.
R5. Cross-company
authorization errors
Medium
Another company's recordings,
results, or performance information
could be exposed or modified.
Enforce company authorization on the server
for every protected operation. Block the
affected operations until corrected and repeat
the two-company tests, including direct record
requests, audio retrieval, modifications, and
deletion.
R6. Outdated or duplicate
processing results after a
retry, role correction, or
deletion
Medium
An old result could overwrite current
data, restore an invalid score, or
recreate removed content.
Check the call availability and the speaker-role
revision before saving results. Prevent
duplicate active tasks and discard outdated
responses. Test delayed responses during
retries, role changes, and deletion.
R7. Partial deletion of
stored call content
Medium
Associated content may remain after a
deletion is requested, creating
inconsistent access or performance
results.
Keep the call in the Deleting state, block
normal access, and exclude it from
performance immediately. Allow retrying the
removal and report success only after all
associated content has been removed.
R8. Incorrect scoring or
Medium
Unresolved answers, outdated
Use shared calculation rules (BR-01 to BR-08)
CallLens RAD Document
Page 26


Table 15 lists the work packages, and Tables 16–23 give the planned period, the leader, the objectives, the tasks, and the
deliverables of each work package. Figure 21 shows the Gantt chart based on the work packages.
Table 15. List of work packages
WP#
Work package title
Members involved
WP1
Research and Requirements Analysis
Volkan Gökaygur; Erhan Yılgın
WP2
System and Interface Design
Volkan Gökaygur; Erhan Yılgın
WP3
Speaker Diarization, Transcription, and Call Processing
Volkan Gökaygur; Erhan Yılgın
WP4
LLM Integration and Call Evaluation
Volkan Gökaygur; Erhan Yılgın
WP5
Web Dashboard Development
Volkan Gökaygur; Erhan Yılgın
WP6
System Integration and Data Consistency
Volkan Gökaygur; Erhan Yılgın
WP7
Testing, Bug Fixing, and Refinements
Volkan Gökaygur; Erhan Yılgın
WP8
Final Documentation, Presentation, and Poster
Volkan Gökaygur; Erhan Yılgın
Table 16. Work Package 1
WP 1: Research and Requirements Analysis
Start date: 2 October 2026    End date: 11 October 2026
Leader:
Volkan Gökaygur
Members involved:
Erhan Yılgın
Objectives: Establish the problem, the stakeholders, and the supported prototype scope. Define consistent use cases, scenarios,
functional requirements, and quality constraints. Identify external service options, permitted test-data sources, and parameters that
require later measurement.
Tasks:
Task 1.1 Domain and Service Research: Examine the manual call-review process and the existing commercial solutions, and
investigate suitable Turkish speech-processing and language-model services with respect to output capabilities, integration
requirements, and cost.
Task 1.2 Requirements Specification: Define the company access, individual upload, question retention, speaker role, reviewer
decision, scoring, performance, retry, and deletion requirements (UC-01 to UC-10).
Task 1.3 Consistency and Feasibility Review: Cross-check the requirements and scenarios, record the risks and the open parameters,
and refine the analysis with supervisor feedback.
Deliverables
D1.1: Requirements and scenario specification.
D1.2: Preliminary service and test-data assessment.
D1.3: Risk register and list of parameters to be measured.
Table 17. Work Package 2
WP 2: System and Interface Design
Start date: 9 October 2026    End date: 18 October 2026
Leader:
Erhan Yılgın
Members involved:
Volkan Gökaygur
CallLens RAD Document
Page 27


Table 18. Work Package 3
WP 3: Speaker Diarization, Transcription, and Call Processing
Start date: 16 October 2026    End date: 1 November 2026
Leader:
Volkan Gökaygur
Members involved:
Erhan Yılgın
Objectives: Implement the backend path from a validated individual upload to a saved speaker-labeled transcript. Preserve the
company ownership, representative identity, call metadata, and the accepted question set. Coordinate the background speech
processing while exposing the pending, active, role-review, and failure states.
Tasks:
Task 3.1 Upload Acceptance and Persistence: Validate supported recordings and required metadata before external processing,
resolve the company representative, and save the audio, the call, and the immutable question set (UC-04, steps 1–4).
Task 3.2 Speech-Service Integration: Integrate diarization and Turkish transcription, validate the returned segments, and retain the
speaker labels and the transcript content for review (UC-04, steps 5–6).
Task 3.3 Background Processing Coordination: Implement the application-wide single active-task constraint, pending tasks, saved
intermediate results, and controlled speech-processing failures (UC-04, flows 4.1, 4.2, 4.4, and 4.0.E2).
Deliverables
D3.1: Upload and call-persistence workflow.
D3.2: Speech-service integration and saved transcripts.
D3.3: Background task coordination and processing-state handling.
Table 19. Work Package 4
WP 4: LLM Integration and Call Evaluation
Start date: 26 October 2026    End date: 15 November 2026
Leader:
Erhan Yılgın
Members involved:
Volkan Gökaygur
Objectives: Integrate role interpretation and question-based evaluation using saved transcripts. Produce validated results for every
retained question with explanations, available evidence, and review reasons. Implement the original and effective answers, the
reviewer decisions, and the consistent Provisional or Final scoring.
Tasks:
Task 4.1 Role Interpretation and Evaluation Requests: Interpret the speaker roles without assuming unresolved assignments and
request the evaluation using the retained questions of the call once the roles are established (UC-04, steps 6–7).
Task 4.2 Output Validation and Scoring: Validate complete question results, preserve the original AI output, calculate the scores
excluding unresolved answers, and determine the review status (UC-04, step 8; BR-01 to BR-05).
Task 4.3 Decisions and Reevaluation: Implement the answer confirmation or correction and the role-change reevaluation, including
the removal of the previous evaluation and its answer decisions when the roles change (UC-06, UC-07).
Deliverables
D4.1: Role-interpretation and evaluation integration.
D4.2: Validated evaluation and scoring logic.
D4.3: Reviewer-decision and reevaluation workflows.
CallLens RAD Document
Page 28


Table 21. Work Package 6
WP 6: System Integration and Data Consistency
Start date: 16 November 2026    End date: 29 November 2026
Leader:
Volkan Gökaygur
Members involved:
Erhan Yılgın
Objectives: Connect the interface, the backend, the persistent storage, and the external processing services into an end-to-end
application. Maintain consistent ownership and evaluation state across asynchronous operations. Ensure that retries, role changes,
and deletion cannot restore invalid data or performance contributions.
Tasks:
Task 6.1 End-to-End Integration: Connect the accepted uploads, the background processing, the reviewer interactions, and the
derived performance through the deployed application (UC-04, UC-09).
Task 6.2 Authorization and Result Guards: Enforce company access for protected operations, prevent duplicate tasks, and reject
responses for unavailable calls or outdated speaker-role revisions (NFR-06, NFR-11).
Task 6.3 Deletion and Derived Results: Integrate complete content removal, the inaccessible Deleting state, the deletion retry, and
the immediate update of the eligible performance inputs (UC-10).
Deliverables
D6.1: Integrated prototype.
D6.2: Company-authorization and asynchronous consistency controls.
D6.3: Integrated deletion and performance-update workflows.
Table 22. Work Package 7
WP 7: Testing, Bug Fixing, and Refinements
Start date: 30 November 2026    End date: 20 December 2026
Leader:
Volkan Gökaygur
Members involved:
Erhan Yılgın
Objectives: Verify the documented workflows and quality constraints using permitted sample recordings and separate company
accounts. Compare the scoring and performance results with manually calculated examples. Measure the processing behavior,
resolve defects, and document the remaining limitations before the final acceptance.
Tasks:
Task 7.1 Functional and Calculation Checks: Execute the documented scenarios SC-01 to SC-11 and verify question retention,
original and effective results, review completion, score calculations, and performance eligibility.
Task 7.2 Security and Failure Checks: Test direct cross-company requests, audio access, retries, late responses, role resets, deletion
during processing, and incomplete deletion (SC-04, SC-08, SC-09, SC-10).
Task 7.3 Usability, Performance, and Regression: Check the Turkish interface on the supported desktop browsers, record the queue
waiting, active processing, and end-to-end times, confirm or revise the targets of NFR-08, NFR-09, and NFR-10, and repeat the
affected checks after fixes.
Deliverables
D7.1: Recorded test outcomes and defect resolutions.
D7.2: Processing measurements and confirmed operational parameters.
D7.3: Refined prototype and documented limitations.
CallLens RAD Document
Page 29


5. Glossary
The following glossary defines the domain-specific terms used in this document.
Company: An organization that defines the access boundary for its reviewer accounts, representatives, questions, and calls.
Company Reviewer: An authorized application user who is assigned to one company and who uploads calls and examines their
evaluation results.
Representative: The company employee who is evaluated in a recording, identified by a stable identifier within that company. A
representative is not an application actor in the current scope.
Customer: The speaker who receives the service in the recording; not an application actor in the current scope.
Call Record: A company-owned record that links a representative, the call date, the audio, the processing state, the retained
question set, and the available review information.
Call Status: The processing and review state of a call record: Pending, Speech Processing, Role Review, Evaluating, Provisional,
Final, Failed, or Deleting. Speech Processing and Evaluating are displayed to the reviewer as ongoing processing.
Processing Slot: The single application-wide capacity to run one call-processing task at a time; further accepted tasks wait in the
Pending state.
Transcript: The saved textual representation of a recorded conversation, organized into speech segments.
Speech Segment: A portion of the conversation that is represented by a speaker label, an assigned role, and text.
Speaker Diarization: The separation of a recording into portions that are associated with different speakers. It does not by itself
establish their customer or representative roles.
Speaker Label: A label that links the segments attributed to the same speaker in one recording.
Speaker Role: The domain assignment Representative, Customer, or Unresolved for a speaker label.
Role Review: The call state in which the speaker roles are unresolved and the reviewer must assign them before the evaluation
can proceed.
Speaker Role Revision: A version number used to determine whether a processing task or result belongs to the current speaker-
role assignment.
Evaluation Question: A company-defined, positively worded Yes/No question in which Yes indicates successful behavior. All
questions have equal weight.
Question Version: The version of a particular question wording. Together with the question identifier, it defines the boundary for
criterion-level comparisons.
Retained Question Set: The question identifiers, texts, and versions saved when a call is accepted. It is immutable, exists
independently of an evaluation, and is reused for reevaluation.
Evaluation: The current assessment of a call for a particular speaker-role revision and retained question set.
Evaluation Item: The assessment of one retained question, including its AI answer, explanation, available evidence, review
reason, and any reviewer decision.
Original AI Answer: The Yes, No, or Unresolved output of the model that is never overwritten by a reviewer answer decision.
Supporting Evidence: The available transcript excerpts that are presented to support the explanation of an evaluation item.
Review Flag: An explanatory indication that an evaluation item requires human confirmation or correction.
Reviewer Decision: The current human Yes/No decision for an item, recorded with its author and decision time.
Effective Answer: The current answer, derived from the reviewer decision when one exists and otherwise from the original AI
answer.
CallLens RAD Document
Page 30


General Call Note: A call-level observation recorded with its author and time. It does not change answers or scores and is
retained after a speaker-role reset.
Representative Performance: Derived results based only on the current final scores of eligible calls: their arithmetic mean, the
criterion success by question identifier and version, and the individual call scores by call date.
Processing Retry: The requeueing of a failed operation for the same saved call, using valid intermediate data where applicable.
Reevaluation: The production of a new evaluation after a confirmed role change, using the existing transcript and the retained
questions. The previous evaluation and its reviewer answer decisions have been removed.
Deleting State: The state of a call after a confirmed deletion has begun and until all associated content has been removed. The
call is inaccessible and excluded from performance in this state.
6. References
[1] Işık University. (n.d.). RAD Template for COMP/SOFT4902/4912 (Requirements Analysis Document template).
COMP/SOFT 4902/4912 Graduation Design Project, course material.
[2] Işık University. (n.d.). Use Case Scenario Examples. COMP/SOFT 4902/4912 Graduation Design Project, course material.
[3] Bruegge, B., & Dutoit, A. H. (2010). Object-Oriented Software Engineering Using UML, Patterns, and Java (3rd ed.).
Prentice Hall. ISBN 978-0-13-606125-0.
[4] United Nations, Department of Economic and Social Affairs. (n.d.). The 17 Goals – Sustainable Development.
https://sdgs.un.org/goals. Accessed on 18 October 2026.
[5] United Nations, Department of Economic and Social Affairs. (n.d.). Goal 8: Promote sustained, inclusive and sustainable
economic growth, full and productive employment and decent work for all. https://sdgs.un.org/goals/goal8. Accessed on 18
October 2026.
[6] Object Management Group. (2017). OMG Unified Modeling Language, Version 2.5.1. https://www.omg.org/spec/UML/2.5.1.
Accessed on 18 October 2026.
[7] PlantUML. (n.d.). PlantUML documentation. https://plantuml.com/. Accessed on 18 October 2026.
[8] OpenAI. (n.d.). API Overview. OpenAI API Reference. https://developers.openai.com/api/reference/overview. Accessed on 18
October 2026.
[9] 
pyannote. 
(n.d.). 
pyannote.audio 
speaker 
diarization 
toolkit. 
Official 
repository 
and 
documentation.
https://github.com/pyannote/pyannote-audio. Accessed on 18 October 2026.
[10] OpenAI. (n.d.). Whisper: Robust Speech Recognition via Large-Scale Weak Supervision. Official repository and
documentation. https://github.com/openai/whisper. Accessed on 18 October 2026.
[11] Sestek. (n.d.). How Hepsiburada Increased QM Efficiency at Call Center (customer case study on automated quality
management). https://sestek.com/how-hepsiburada-increased-qm-efficiency-at-call-center. Accessed on 18 October 2026.
[12] OpenText. (n.d.). OpenText Qfiniti AutoScore (product overview). https://www.opentext.com/assets/documents/en-
US/pdf/opentext-qfiniti-autoscore-po-en.pdf. Accessed on 18 October 2026.
[13] Republic of Türkiye. (2016). Personal Data Protection Law (Kişisel Verilerin Korunması Kanunu), Law No. 6698, Official
Gazette No. 29677, 7 April 2016. Personal Data Protection Authority (KVKK). https://www.kvkk.gov.tr/. Accessed on 18 October
2026.
CallLens RAD Document
Page 31
