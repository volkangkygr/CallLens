IŞIK UNIVERSITY
COMP/SOFT 4902/4912
Graduation Design Project
CallLens: AI-Assisted Quality Evaluation of Turkish
Customer Service Calls
Volkan Gökaygur / 21COMP1009
Erhan Yılgın / 19COMP1039
SYSTEM DESIGN DOCUMENT
October 2026
CallLens — System Design Document
1


1. Introduction
CallLens is a web-based system designed to support the quality evaluation of recorded Turkish customer 
service calls through artificial intelligence and human review. The system combines speaker diarization, 
speech-to-text transcription, company-specific question-based evaluation, and representative performance 
monitoring within a unified web application.
The proposed architecture consists of a React-based frontend [6], a Python backend using FastAPI [7], 
Firebase services [8] for authentication and persistent data storage, and a background processing subsystem 
that uses the Groq Whisper API [12] with local mlx-whisper fallback and pyannote [13] diarization for speech processing. An external large language model service, 
initially Gemini API [14], is used to evaluate transcribed conversations against company-defined Yes/No 
questions and generate explanations and supporting evidence.
The system design emphasizes company-level data isolation, secure access control, reliable background 
processing, maintainability, and low operational cost. These design goals are derived from the functional and 
nonfunctional requirements established in the CallLens Requirements Analysis Document (RAD) [1]. The 
architecture separates user interaction, application logic, speech processing, AI-based evaluation, and data 
management into distinct responsibilities to support controlled processing, consistent evaluation results, and 
future maintenance.
This System Design Document (SDD) describes the proposed software architecture, subsystem decomposition, 
hardware and software mapping, persistent data management, access control and security mechanisms, global 
software control, boundary conditions, and subsystem services. It provides the technical design decisions 
required to guide the implementation of CallLens while maintaining consistency with the previously defined 
requirements [1]. The structure of this document follows the course SDD template [2], and the design approach 
follows the system design activities presented in [3] and [4].
1.1. Purpose of the System
The purpose of CallLens is to support companies in evaluating the quality of recorded Turkish customer service 
calls by reducing the manual effort required for call review. Traditional evaluation requires quality reviewers to 
listen to recordings, assess representative behavior against company-defined questions, and record the results 
manually.
CallLens aims to simplify this process by automatically identifying speakers, converting Turkish speech into text, 
and evaluating the representative's performance using company-specific Yes/No questions. Each AI-generated 
evaluation includes an answer, an explanation, and relevant supporting evidence from the conversation. 
Uncertain results are flagged for human review.
The system allows authorized company reviewers to inspect recordings and transcripts, correct speaker 
assignments and evaluation answers, add notes, and monitor representative performance through a web-based 
dashboard. Evaluation results remain subject to human review, and the system does not make employment or 
disciplinary decisions.
By integrating speech processing, AI-assisted evaluation, and reviewer interaction, CallLens aims to provide a 
more efficient, consistent, and transparent approach to customer service quality evaluation while maintaining 
company-level data isolation.
1.2. Design Goals
The design of CallLens is guided by the nonfunctional requirements established in the Requirements Analysis 
Document (RAD) [1]. The main design goals are security, reliability, performance, maintainability, usability, and 
cost efficiency. The proposed architecture addresses these goals through the following design decisions.
CallLens — System Design Document
2


1. Security and Company Data Isolation (NFR-11, NFR-12, NFR-13)
CallLens is designed as a multi-tenant application in which each reviewer account belongs to exactly one 
company. Firebase Authentication [10] will manage user authentication, while the Python backend will verify the 
authenticated user's company association and enforce company-specific authorization for every protected 
operation. Firebase Firestore [9] provides persistent application records; call audio is stored on local disk under 
backend/storage/audio/ to limit Firebase Spark plan cost, with access restrictions enforced by the backend. Service credentials will be 
protected, and communication with external services will use HTTPS.
2. Reliability and Data Consistency (NFR-04, NFR-05, NFR-06, NFR-07)
The system will preserve accepted calls, question snapshots, transcripts, evaluation results, and reviewer 
decisions in persistent storage. Background processing will use controlled task states and allow failed 
operations to be retried without creating duplicate call records. When speaker roles are corrected, the previous 
evaluation and associated reviewer decisions will be invalidated and removed before reevaluation. Outdated 
processing results will be prevented from overwriting current data, and confirmed call deletion will block access 
and remove the call from performance calculations.
3. Performance and Controlled Processing (NFR-08, NFR-09, NFR-10)
CallLens will process recordings asynchronously through a dedicated background worker, allowing reviewers to 
continue using the web interface while processing is ongoing. A persistent task queue will limit processing to 
one active task across the application, while additional accepted calls remain pending. Speech processing uses 
Groq Whisper API with local mlx-whisper fallback and local pyannote [13] on the development computer. Processing performance will be measured 
against the initial RAD targets, including the 15-minute active processing target for ten-minute recordings and 
the 3-second response target for review pages.
4. Maintainability and Modularity (NFR-14, NFR-17, NFR-18)
The architecture separates the React frontend, FastAPI backend, speech-processing subsystem, language-
model integration, scoring logic, and data-access responsibilities. These components will communicate through 
defined interfaces, reducing dependencies between implementation details. The language-model integration will 
be designed so that the initially selected Gemini API can be replaced with another compatible provider without 
changing the scoring rules or company-access logic. Configuration values and service credentials will be 
managed separately from application source code.
5. Usability and Human Oversight (NFR-01, NFR-02, NFR-03, NFR-21, NFR-22)
The React-based interface will provide Turkish navigation, instructions, and error messages. Evaluation results 
will clearly distinguish original AI answers, reviewer decisions, supporting evidence, uncertainty flags, and 
Provisional or Final scores. Reviewers will be able to correct evaluation answers and speaker roles, with explicit 
confirmation required for destructive operations. The system will support human judgment rather than 
automatically making employment-related decisions.
6. Cost Efficiency and Resource Management (NFR-16, NFR-23)
CallLens will prioritize free or low-cost technologies suitable for an academic prototype. The React and FastAPI 
applications, together with the Groq/mlx-whisper and pyannote speech-processing components, will initially run on a 
MacBook Air M1 with 8 GB RAM. Firebase Firestore and a Gemini API model with an available free tier will be 
used within their applicable quotas and service conditions. The system will avoid unnecessary duplicate 
processing requests and use a single active processing worker to control resource consumption. Hardware 
limitations, processing times, service quotas, and potential costs will be evaluated during implementation and 
testing.
7. Design Trade-offs and Priorities
The design goals above cannot all be maximized at the same time [4]. For CallLens, security with company data 
isolation and reliability with data consistency have the highest priority, because the system stores company 
CallLens — System Design Document
3


recordings and produces results that reviewers rely on. Performance, cost efficiency, and development effort 
are balanced against these two goals. The main trade-offs are the following:
• Performance vs. cost: Local pyannote diarization and mlx-whisper fallback reduce reliance on paid compute; Groq 
Whisper API usage and local storage (instead of Cloud Storage for audio) limit Firebase Spark cost. Model sizes 
and runtime settings will consider the 8 GB limit, and the 15-minute processing target for ten-minute recordings 
will be verified by measurement.
• Performance vs. reliability and consistency: A single active processing task, transactional acquisition of the 
processing slot, and role-revision checks reduce throughput and add processing overhead. They are accepted 
because they prevent duplicate processing, stale results overwriting current data, and results being stored for 
deleted calls. Reviewers can continue to use the interface while additional calls remain Pending.
• Security vs. simplicity and development effort: Routing every protected operation through the FastAPI 
backend, instead of allowing the browser to access Firebase data directly, adds an additional layer and more 
backend code. It is accepted because company-level authorization is then enforced in one place for all 
operations.
• Maintainability vs. development effort: Separating the language-model integration and data-access 
components behind defined interfaces requires additional code, but allows the Gemini API or the storage 
implementation to be replaced without changing scoring rules or authorization logic.
• Automation vs. human oversight: Flagging uncertain answers and unresolved speaker roles for reviewer 
attention reduces full automation. It is accepted because the purpose of CallLens is to support human judgment, 
not to replace it.
• Delivery time vs. functionality: Because of the limited project time, features such as application-level backup 
restoration, automatic retention expiry, and account administration are excluded from the prototype, as specified 
in the RAD [1], so that the core evaluation workflow can be completed and tested.
These design goals and trade-offs guide the architectural decisions described in the following sections and 
provide a basis for evaluating the suitability of the proposed system design.
1.3. Definitions, Acronyms, and Abbreviations
SDD (System Design Document): A document describing the software architecture, subsystem responsibilities, 
interfaces, hardware/software mapping, data management, and security design of the proposed system.
RAD (Requirements Analysis Document): A document specifying the system’s functional and nonfunctional 
requirements, use cases, business rules, and analysis models.
AI (Artificial Intelligence): Technologies that enable automated speech processing and question-based 
evaluation within CallLens.
LLM (Large Language Model): An AI model used to evaluate transcribed conversations against company-
specific questions and generate answers, explanations, and supporting evidence.
ASR (Automatic Speech Recognition): The process of converting spoken language into written text.
Speaker Diarization: The process of identifying and separating speech segments according to their speakers 
without necessarily determining their customer or representative roles.
Transcript: A textual representation of a recorded conversation organized into speaker-labeled segments.
Reviewer: An authenticated company user authorized to examine calls, manage evaluation questions, correct 
results, add notes, and view representative performance.
Multi-Tenancy: An architectural approach in which multiple companies use the same application while their data 
remains isolated.
CallLens — System Design Document
4


Frontend: The client-side part of the application responsible for presenting the user interface and handling user 
interactions.
Backend: The server-side part of the application responsible for business logic, authorization, data operations, 
and coordination between subsystems.
API (Application Programming Interface): A defined interface that enables communication and data exchange 
between software components or external services.
React: A JavaScript library used to develop the web-based user interface of CallLens [6].
FastAPI: A Python web framework used to implement the backend API of CallLens [7].
Firebase: A cloud-based platform providing authentication, database, and file storage services for CallLens [8].
Cloud Firestore: Firebase’s NoSQL document database used to store persistent application data [9].
Cloud Storage: A Firebase file storage service [11]; call audio in this prototype is stored on local disk instead (Section 3.4).
Firebase Authentication: A Firebase service used to authenticate reviewer accounts [10].
Whisper: A speech recognition model used to transcribe Turkish call recordings into text [12].
pyannote: A speech processing toolkit used to identify and distinguish speakers within recorded calls [13].
Background Worker: A processing component that executes long-running tasks independently of interactive 
user requests.
Persistent Task Queue: A mechanism that retains pending processing tasks and coordinates their execution 
across application sessions or process restarts.
Question Snapshot: The identifiers, texts, and versions of evaluation questions retained for a call when its 
upload is accepted.
Evaluation Item: The result associated with a retained evaluation question, including the AI answer, explanation, 
evidence, review reason, and optional reviewer decision.
Provisional Evaluation: An evaluation containing unresolved answers or review items that must be addressed 
before the evaluation becomes Final.
Final Evaluation: An evaluation in which every retained question has an effective Yes/No answer and all 
required review items have been resolved.
Role Revision: A version indicator used to distinguish the current speaker-role assignment from outdated 
assignments and processing results.
Access Matrix: A representation of which actors are permitted to perform specific operations on protected 
system resources.
NFR (Nonfunctional Requirement): A requirement defining a quality attribute or operational constraint of the 
system, such as security, reliability, performance, or maintainability.
FR (Functional Requirement): A requirement specifying an observable behavior or function that the system 
must provide.
BR (Business Rule): A rule defining how evaluation, scoring, correction, and performance calculations must 
operate.
UML (Unified Modeling Language): A standardized modeling language used to represent software architecture, 
components, deployment structures, and system interactions [5].
CallLens — System Design Document
5


2. Current Software Architecture
CallLens is not intended to replace an existing software application. The current approach to customer service 
call quality evaluation is primarily manual. Quality reviewers listen to recorded customer service conversations, 
assess representative behavior according to company-specific evaluation questions, record their answers, 
calculate scores, and add comments when necessary.
This manual process does not rely on an integrated software architecture for automated transcription, speaker 
identification, or AI-assisted evaluation. Reviewers must identify relevant parts of conversations themselves, 
which can increase workload and lead to inconsistencies between evaluations.
CallLens is proposed as a web-based solution that integrates these activities into a unified system. It aims to 
reduce repetitive manual work through automated speech processing and initial evaluation while preserving 
human review and correction of the results.
3. Proposed Software Architecture
3.1. Overview
CallLens adopts a modular, layered software architecture that separates user interaction, application logic, 
speech processing, AI-assisted evaluation, and persistent data management. This separation allows each 
subsystem to have clearly defined responsibilities while supporting the functional and nonfunctional 
requirements established in the Requirements Analysis Document (RAD) [1].
The proposed architecture consists of five main subsystems:
Presentation Subsystem: Implements the React-based web interface through which company reviewers 
authenticate, upload recordings, manage evaluation questions, inspect call results, correct evaluations, add 
notes, and view representative performance.
Application and Business Logic Subsystem: Uses Python and FastAPI to handle application requests, enforce 
company-level authorization, manage call records and question versions, calculate evaluation scores, and 
coordinate the other subsystems.
Speech Processing Subsystem: Uses Groq Whisper API with local mlx-whisper fallback and pyannote to process 
uploaded Turkish recordings, distinguish speakers, and generate speaker-labeled transcript segments. Processing is 
performed by a dedicated local background worker.
AI Evaluation Subsystem: Communicates with the external Gemini API to interpret speaker roles and evaluate 
transcripts against company-specific Yes/No questions. It validates the returned answers, explanations, 
evidence, and uncertainty indicators before the results are stored.
Data Management Subsystem: Uses Firebase Authentication and Cloud Firestore for authentication and persistent 
application records; protected call audio is stored on local disk (backend/storage/audio/) under backend control.
The Presentation Subsystem communicates with the Application and Business Logic Subsystem through 
defined API endpoints. The backend coordinates background tasks, communicates with the AI Evaluation and 
Data Management Subsystems, and provides validated results to the web interface. The Speech Processing 
Subsystem performs long-running transcription and diarization tasks independently of interactive web requests.
Company-specific access restrictions are enforced through backend authorization checks, while the persistent 
data infrastructure maintains the separation of company records.
Figure 1 presents the high-level package structure of CallLens and the relationships between its main 
subsystems as a UML package diagram [5]. The figure shows the principal dependencies, which originate from 
the Application and Business Logic Subsystem. In addition, the Speech Processing Subsystem stores its 
validated transcript segments through the Data Access Service of the Data Management Subsystem, as shown 
CallLens — System Design Document
6


in the component diagrams in Figures 4 and 6. The detailed component architecture and subsystem interfaces 
are described in Sections 3.2 and 4.
Figure 1. CallLens High-Level Package Diagram
CallLens — System Design Document
7


3.2. System Decomposition
CallLens is decomposed into five main subsystems based on their responsibilities: Presentation, Application 
and Business Logic, Speech Processing, AI Evaluation, and Data Management. This modular decomposition 
separates user interaction, application operations, computationally intensive speech processing, language-
model evaluation, and persistent storage.
Each subsystem exposes defined services to other subsystems, while its internal implementation details remain 
encapsulated. The decomposition supports maintainability, controlled background processing, data consistency, 
and company-level isolation, as required by the RAD [1].
3.2.1. Presentation Subsystem
The Presentation Subsystem is implemented using React [6] and provides the web-based interface for 
authenticated company reviewers.
Its main responsibilities are:
• Displaying the login interface and handling user authentication interactions.
• Providing multi-file call upload forms, the Representatives screen, company-specific evaluation question management, and call lists.
• Displaying recorded audio, speaker-labeled transcripts, evaluation answers, explanations, supporting 
evidence, and review flags.
• Supporting reviewer corrections of evaluation answers and speaker roles.
• Providing general call notes and representative performance charts.
• Displaying processing states, validation errors, and confirmation dialogs for destructive operations.
The Presentation Subsystem communicates with the Application and Business Logic Subsystem through HTTP-
based API requests. It does not directly implement scoring rules or determine authorization to access company 
resources.
Figure 2. Presentation Subsystem Component Diagram
CallLens — System Design Document
8


3.2.2. Application and Business Logic Subsystem
The Application and Business Logic Subsystem is implemented using Python and FastAPI [7]. It serves as the 
central coordination layer of CallLens.
Its main responsibilities are:
• Validating authenticated requests and enforcing company-level authorization.
• Validating uploaded recordings (including multi-file batch submissions), representative information, and call dates.
• Managing company-specific evaluation questions and retaining their identifiers, texts, and versions for each 
accepted call.
• Creating and managing call records and their processing states.
• Scheduling background processing tasks and ensuring that only one task is actively processed across the 
application.
• Applying the evaluation and scoring rules BR-01 through BR-08 defined in the RAD.
• Managing reviewer answer decisions, speaker-role corrections, and general notes.
• Calculating representative performance using only eligible current Final evaluations.
• Coordinating call deletion, retry operations, and the rejection of outdated processing results.
This subsystem communicates with the Speech Processing, AI Evaluation, and Data Management Subsystems. 
It remains responsible for enforcing business rules independently of the language model’s responses.
Figure 3. Application and Business Logic Subsystem Component Diagram
3.2.3. Speech Processing Subsystem
The Speech Processing Subsystem is responsible for converting supported Turkish customer service 
recordings into speaker-labeled transcripts. It uses the Groq Whisper API with local mlx-whisper fallback for Turkish 
automatic speech recognition and pyannote [13] for speaker diarization through a dedicated Python background worker.
Its main responsibilities are:
• Retrieving accepted audio recordings for processing.
• Identifying speech segments belonging to different speakers.
• Converting spoken Turkish into text.
• Combining speech recognition and diarization outputs into speaker-labeled transcript segments.
• Validating that the processed recording contains two to four distinct speaker labels (exactly one Representative after role assignment).
• Returning validated transcript segments or structured processing errors to the coordinating backend. Validated 
segments are persisted through the Data Access Service of the Data Management Subsystem under the control 
of the Processing Task Coordinator, which confirms the task identity and role revision before the result is 
accepted.
Speaker diarization identifies speakers but does not independently determine whether a speaker is the 
customer or the representative. Role interpretation is handled by the AI Evaluation Subsystem, with unresolved 
assignments requiring reviewer attention.
CallLens — System Design Document
9


Figure 4. Speech Processing Subsystem Component Diagram
3.2.4. AI Evaluation Subsystem
The AI Evaluation Subsystem is responsible for interpreting speaker roles and generating initial evaluations 
using an external large language model service. Gemini API [14] is the initially selected provider.
Its main responsibilities are:
• Interpreting speaker-labeled transcripts to propose customer and representative roles.
• Identifying unresolved or uncertain speaker-role assignments.
• Preparing evaluation requests using the established speaker roles and the retained company question set.
• Obtaining a Yes, No, or unresolved result for every retained question.
• Obtaining explanations, relevant transcript evidence, and uncertainty information for the generated results.
• Returning supplementary review signals (sentiment, escalation risk, knockout failure) that do not alter BR-03 scoring.
• Validating the completeness and structure of external model responses.
• Returning validated evaluation results or controlled error information to the Application and Business Logic 
Subsystem.
The AI Evaluation Subsystem does not calculate final scores or override reviewer decisions. These 
responsibilities remain within the Application and Business Logic Subsystem.
Figure 5. AI Evaluation Subsystem Component Diagram
3.2.5. Data Management Subsystem
The Data Management Subsystem provides authentication integration and persistent storage through Firebase 
services [8]. It uses Firebase Authentication [10] for reviewer authentication, Cloud Firestore [9] for structured 
application records; call audio files are stored on the local development disk, not in Cloud Storage [11].
Its main responsibilities are:
• Supporting authentication of project-provisioned reviewer accounts.
• Storing company associations, representative information, evaluation questions, and question versions.
• Persisting call records, retained question snapshots, processing states, transcript segments, evaluations, 
reviewer decisions, and general notes.
• Maintaining persistent background task information required for controlled processing and retry operations.
• Storing and retrieving protected audio recordings.
CallLens — System Design Document
10


• Supporting company-specific data access and deletion of associated call content.
Protected data operations are coordinated through the backend, which determines the company context from 
the authenticated account and applies authorization checks. Firebase security configuration provides additional 
protection according to the selected access architecture.
Figure 6. Data Management Subsystem Component Diagram
3.2.6. Subsystem Interaction and Dependencies
The Presentation Subsystem sends authenticated application requests to the Application and Business Logic 
Subsystem. The backend validates each operation and communicates with the Data Management Subsystem 
to retrieve or modify authorized records.
When a valid recording is uploaded, the backend saves the recording, call information, and retained question 
snapshot before adding the processing task to the persistent queue. The Speech Processing Subsystem 
subsequently generates a speaker-labeled transcript.
The AI Evaluation Subsystem proposes the speaker roles. If the roles cannot be established, the call enters the 
Role Review state without generating an evaluation. Otherwise, the AI Evaluation Subsystem processes the 
retained questions and returns structured results. The backend validates and stores the results, applies the 
scoring rules, and updates the call status.
Reviewer corrections, retries, and call deletion are coordinated by the backend to preserve data consistency. 
Role corrections invalidate previous evaluations and associated answer decisions before triggering reevaluation 
with the retained questions and existing transcript. Outdated processing responses are discarded.
The resulting architecture maintains clear boundaries between the five subsystems and provides the foundation 
for the UML component diagrams and subsystem service definitions presented in the SDD.
3.3. Hardware/Software Mapping
CallLens is designed to operate as a locally hosted web application that integrates cloud-based data storage, 
authentication, and external AI evaluation services. The initial development and demonstration environment is a 
MacBook Air with an Apple M1 processor and 8 GB of RAM. The proposed deployment separates locally 
executed application components from externally hosted services.
1. Client Environment
The Presentation Subsystem is implemented using React and executes in a desktop web browser. Google 
Chrome and Safari are the targeted browsers, as specified in the RAD [1]. Reviewers access the application 
through a browser, which communicates with the locally hosted FastAPI backend using HTTP requests. The 
browser is responsible for displaying the interface and submitting user interactions, while sensitive business 
operations and authorization decisions are handled by the backend.
CallLens — System Design Document
11


2. Local Application Environment
The Application and Business Logic Subsystem is hosted on the development computer using Python and 
FastAPI. It manages API requests, validates user authorization, coordinates application operations, and applies 
the scoring and performance rules. A separate Python background worker executes long-running audio-
processing tasks independently of interactive API requests. The worker processes one active task at a time, 
while additional accepted tasks remain in a persistent queue. The task coordination mechanism stores 
processing states and task information in Cloud Firestore so that accepted tasks can be recovered after 
application restarts.
3. Local Speech Processing Environment
The Speech Processing Subsystem runs on the same MacBook Air: pyannote diarization locally, Turkish speech-to-text 
via Groq Whisper API with mlx-whisper fallback, and Python modules to combine and validate speaker-labeled segments. 
These components are executed by the background worker. Model sizes and runtime settings will consider the 8 GB limit.
4. Cloud-Based Firebase Services
Firebase provides externally hosted infrastructure for authentication and persistent storage. Firebase 
Authentication authenticates provisioned company reviewer accounts. Cloud Firestore stores company 
information, representatives, questions, metadata, snapshots, transcripts, evaluation results, reviewer 
decisions, notes, and processing tasks. Call audio is stored under backend/storage/audio/ on the local machine. The 
Python backend accesses Firebase through appropriate SDKs and authenticated service interfaces.
5. External AI Evaluation Service
The AI Evaluation Subsystem communicates with Gemini API through HTTPS. During background processing, 
the worker invokes the AI Evaluation Subsystem, which sends speaker-labeled transcript information and 
retained evaluation questions to the external service. Gemini returns structured role interpretations and 
question-based results, which are validated before the backend stores them. The integration allows 
replacement of the LLM provider without changing scoring or authorization logic.
6. Communication and Deployment Considerations
Browser-to-backend communication uses HTTP on the local development environment. Backend-to-Firebase 
and backend-to-Gemini communication use authenticated HTTPS requests. FastAPI and the worker coordinate 
through persistent task information. In Figure 7, the “Local task coordination” path between the FastAPI 
backend and the background worker represents this coordination, which is realized through the task records 
stored in Cloud Firestore. No dedicated production server or specialized external computing hardware is initially 
required. The local computer must remain operational for background processing to continue. Processing 
performance will be measured using supported sample recordings while one active task is processed at a time.
Figure 7 presents the UML Deployment Diagram [5] showing the local development computer, browser 
execution environment, FastAPI application, background worker, local speech-processing components, 
Firebase services, external Groq Whisper API, and external Gemini API, together with their communication paths. mlx-whisper, 
pyannote diarization, and local audio files run on the development machine within the background worker process.
CallLens — System Design Document
12


Figure 7. CallLens Hardware and Software Deployment Diagram
3.4. Persistent Data Management
CallLens uses Firebase Cloud Firestore [9] as its NoSQL document database. Call audio is stored on local disk at 
backend/storage/audio/{companyId}/; Firestore holds protected audioPath references only. Firebase Authentication [10] manages reviewer authentication. The data 
management design supports company-level isolation, question versioning, evaluation consistency, background 
task recovery, and permanent call deletion, in accordance with the Requirements Analysis Document (RAD) [1].
1. Database Structure
Cloud Firestore organizes application data into collections and documents. The proposed logical data structure 
includes the following entities:
Entity
Stored Information
Company
Company identifier and company information.
Reviewer
Authentication user identifier and associated company identifier.
Representative
Company-specific representative identifier and name.
EvaluationQuestion
Question identifier, text, version, and company association.
CallRecord
Call identifier, company, representative, call date, audio reference, processing status, and role 
revision.
CallLens — System Design Document
13


Entity
Stored Information
QuestionSnapshot
Question identifiers, texts, and versions retained when a call is accepted.
Transcript
Speaker-labeled speech segments and associated role information.
Evaluation
Original AI score, current score, Provisional or Final status, and associated role revision.
EvaluationItem
Retained question reference, AI answer, explanation, evidence, uncertainty information, and 
reviewer decision.
GeneralNote
Note content, author, creation time, and associated call.
ProcessingTask
Call reference, processing stage, task state, revision information, and error information.
Database selection. Cloud Firestore was selected instead of a relational database for the following reasons: (a) 
it is a managed service, so no database server has to be installed or operated on the 8 GB development 
computer; (b) records and background task states persist independently of the local process, which the restart-
recovery design requires; (c) it integrates with Firebase Authentication; and (d) its transactions support the transactional acquisition of the processing slot 
described in Section 3.6. The main trade-off is that Firestore offers no joins or ad hoc aggregation queries. 
Therefore, representative performance is calculated by the backend from eligible current Final evaluations 
instead of by database queries. Audio files are large binary objects stored on local disk (not in Firestore) to limit 
Firebase Spark cost; Firestore retains only protected path references.
Collection structure. Company-specific records are grouped under their associated company identifiers. 
Question snapshots, transcript segments, evaluations, and notes are stored as subcollections of their 
corresponding calls. Only the processing task collection is a top-level collection, because the single-active-task 
restriction applies across the whole application. The collection hierarchy is the following:
Collection / Document Path
Entity
Description
companies/{companyId}
Company
Company information.
companies/{companyId}/reviewers/{reviewerId}
Reviewer
The document identifier is the Firebase 
Authentication user identifier; stores the company 
association.
companies/{companyId}/representatives/
{representativeId}
Representative
Representative name and active flag; created or updated on the Representatives screen.
companies/{companyId}/questions/{questionId}
EvaluationQuestion
Stable question identifier with the current version 
number and text.
companies/{companyId}/questions/{questionId}/
versions/{versionNo}
EvaluationQuestion
Text of each question version; previous versions 
are preserved for existing calls.
companies/{companyId}/calls/{callId}
CallRecord
Call metadata, audio reference, processing status, 
role revision, and current speaker-role 
assignments.
…/calls/{callId}/questionSnapshot/{questionId}
QuestionSnapshot
Question identifier, text, and version retained 
when the call is accepted.
…/calls/{callId}/segments/{segmentId}
Transcript
One speaker-labeled transcript segment per 
document.
…/calls/{callId}/evaluations/{evaluationId}
Evaluation
Original and current scores and Provisional or 
Final status for one role revision. Optional 
transcriptCorrections (segmentId, original, 
corrected, reason) lists AI reading fixes; segment 
text is unchanged and scoring is unaffected.
…/evaluations/{evaluationId}/items/{questionId}
EvaluationItem
One item per retained question with the AI result 
and the optional reviewer decision.
…/calls/{callId}/notes/{noteId}
GeneralNote
General call notes.
…/calls/{callId}/csatVotes/{voteId}
CsatVote
Optional public CSAT scores linked by token (see /csat/:token).
processingTasks/{taskId}
ProcessingTask
Application-wide task queue; each task stores its 
company and call identifiers.
CallLens — System Design Document
14


The key fields of the main entities are the following. Field names are indicative and may be refined during 
implementation without changing the requirements defined in the RAD [1].
Entity
Key Fields
Relationships
CallRecord
callId, companyId, representativeId, callDate, audioPath (local 
disk path under backend/storage/audio/), processingStatus (e.g., Pending, 
Processing, Role Review, Failed, Deleting, Completed), 
processingStage, roleRevision, speakerRoles (speaker label to 
customer, representative, or unresolved), errorCategory, 
createdAt, createdBy
Belongs to one company and one 
representative; parent of the question 
snapshot, transcript segments, evaluations, 
and notes.
TranscriptSegment
segmentId, order, speakerLabel, startTime, endTime, text
Belongs to one call. Segments are stored as 
separate documents so that a long 
transcript does not approach the Firestore 
document size limit. Roles are kept in the 
call record, not in the text.
Evaluation
evaluationId, roleRevision, originalScore, currentScore, status 
(Provisional or Final), createdAt
Belongs to one call and one role revision; 
contains one item per retained question.
EvaluationItem
questionId, questionVersion, aiAnswer (Yes, No, or Unresolved), 
explanation, evidence (transcript segment references), 
uncertaintyFlag, reviewReason, reviewerDecision (Yes, No, or 
none), decidedBy, decidedAt
Refers to one question in the call’s question 
snapshot. The AI result and the reviewer 
decision are stored in separate fields.
QuestionSnapshot
questionId, text, version
Copy of the company’s current questions at 
acceptance; independent of later question 
edits.
EvaluationQuestion
questionId, companyId, currentVersion, text, createdAt; versions: 
versionNo, text, createdAt
Belongs to one company; editing creates a 
new version.
Representative
representativeId, companyId, name
Referenced by call records.
GeneralNote
noteId, callId, content, authorId, createdAt
Belongs to one call.
ProcessingTask
taskId, companyId, callId, stage, state (e.g., Pending, Active, 
Completed, Failed, Invalidated), roleRevision, ownerId, 
startedAt, lastUpdated, errorCategory
Refers to one call and the role revision it 
was created for.
2. Question Versioning and Evaluation Storage
Each evaluation question has a stable identifier and a version number. Editing a question creates a new version 
while preserving the previous versions required by existing calls. When a recording is accepted, CallLens stores 
a snapshot of the company’s current evaluation questions, including their identifiers, texts, and versions. This 
snapshot remains independent of evaluation results and is retained even if processing fails or a speaker-role 
correction removes an existing evaluation. Each evaluation stores original AI results separately from reviewer 
decisions. Current effective answers and scores are determined according to the RAD business rules. Only a 
current eligible Final evaluation contributes to representative performance.
3. Audio and Transcript Storage
Uploaded MP3 and WAV recordings are stored on local disk at backend/storage/audio/{companyId}/. Cloud Firestore retains metadata 
and protected path references. Transcripts are stored as speaker-labeled segments containing recognized 
text and speaker associations. Speaker-role assignments are maintained separately from transcript text so that 
role corrections do not require retranscription. Audio files and transcript records are accessible only through 
authorized operations.
4. Background Task Persistence
Processing tasks are recorded in Cloud Firestore to preserve their state across application restarts. Each task is 
associated with a call and its processing or role revision. The backend and worker coordinate to maintain one 
active task. Pending tasks can be recovered on restart, while successfully completed processing stages may be 
reused during retry. Before storing a result, the backend verifies the call still exists, is not being deleted, and has 
the expected role revision; outdated results are rejected.
CallLens — System Design Document
15


5. Data Access and Encapsulation
The Python backend provides the application-level interface to persistent data. Dedicated data-access 
components encapsulate Firestore queries and local audio file operations, separating storage implementation 
from business rules. For protected operations, the backend derives the company identifier from the 
authenticated reviewer and checks resource ownership. Client-provided company identifiers are not accepted 
as authorization evidence. Firebase configuration and protected service credentials provide additional 
safeguards. Authentication, authorization and storage access are described in Section 3.5.
6. Data Consistency and Deletion
A confirmed speaker-role correction advances role revision, removes the previous evaluation and associated 
reviewer decisions, and queues reevaluation using the retained question snapshot and existing transcript. The 
audio, transcript text and general notes remain. A confirmed call deletion immediately moves the call to 
Deleting, prevents normal access, invalidates outstanding tasks and excludes the call from performance 
calculations. The system then removes audio, question snapshot, transcript, evaluation, decisions and notes. 
Incomplete deletion remains inaccessible until removal succeeds. Late results cannot recreate deleted content.
7. Persistence and Recovery Limitations
Cloud Firestore and local audio files retain successfully saved records independently of the local process. 
Pending tasks remain available after restarts. The prototype does not include automatic retention expiry or 
application-level backup restoration, as specified in RAD [1]. Persistent storage does not guarantee recovery 
from every possible data-loss scenario. The design supports secure record handling, consistent evaluation and 
controlled background processing.
3.5. Access Control and Security
CallLens implements company-based access control to protect customer service recordings, transcripts, 
evaluation results, and other company-specific information. The security design follows authentication, company 
isolation, and limited data exposure requirements specified in the RAD [1].
1. User Model and Access Control Policy
CallLens uses a multi-tenant architecture in which each authenticated reviewer account belongs to exactly one 
company. All reviewers belonging to the same company have identical permissions. No public self-registration, 
company switching, or application-level account administration is provided. Initial company and reviewer 
accounts are provisioned by the project team. Access is determined by the authenticated account’s company 
association; other-company data is inaccessible.
CallLens — System Design Document
16


2. Access Matrix
Table 1 defines access permissions for the main protected resources of CallLens.
Resource
Same-Company Reviewer
Other-Company 
Reviewer
Unauthenticated User
Company information
Read
Denied
Denied
Evaluation questions
Read, Create, Edit
Denied
Denied
Representative records
Read, Create during upload
Denied
Denied
Call records
Read, Create, Delete
Denied
Denied
Audio recordings
Upload, Read, Delete
Denied
Denied
Transcripts
Read
Denied
Denied
Speaker-role assignments
Read, Correct
Denied
Denied
Evaluation results
Read, Confirm, Correct
Denied
Denied
General notes
Read, Create
Denied
Denied
Performance information
Read
Denied
Denied
The access matrix represents protected application operations. Internal processing and storage operations are 
performed by trusted backend components. Reviewers cannot directly modify transcript text, delete evaluation 
questions, or manage other reviewer accounts through the application.
3. Authentication Mechanism
Firebase Authentication will provide email/password authentication for project-provisioned reviewer accounts. 
After sign-in, React includes a token in protected API requests. FastAPI validates the authentication token with 
Firebase Admin SDK, determines the authenticated identity, and retrieves its trusted company association. 
Missing, invalid, or expired credentials are rejected. Password verification is handled by Firebase, and plaintext 
passwords are not stored by the backend.
4. Authorization and Company Isolation
FastAPI enforces authorization for every protected operation. For each request it verifies the authenticated 
company and ownership of the requested call, question, representative, transcript, evaluation, note or 
performance record. Client-supplied company identifiers are not trusted. Protected audio retrieval and deletion 
are also authorized; storage references are not public unrestricted links. The same policy applies to direct API 
requests.
5. Data Protection and Encryption
Communication with external services uses HTTPS. Local browser-to-backend communication may use HTTP 
over loopback; HTTPS is required if later made accessible across a network. Firebase-managed storage 
protection is used for persisted data. External LLM requests contain only necessary transcript and evaluation 
information.
6. Credential and Key Management
Firebase service credentials and Gemini API keys are stored outside the React frontend and excluded from 
source control. Backend configuration uses environment variables or protected local configuration files. Secrets 
are not included in submitted code, documents or logs. Reviewers do not receive administrative service 
credentials.
7. Secure Logging and Error Handling
Logs record diagnostic information such as task identifiers, stages and error categories without storing 
passwords, API keys, complete recordings or full transcripts. Unauthorized requests return controlled errors. 
CallLens — System Design Document
17


The system rejects outdated processing results and prevents deleted or invalidated evaluations from being 
restored.
8. Security Scope and Limitations
These measures target an academic prototype. Separate company accounts will test denial of cross-company 
access to calls, recordings, results, performance information and deletion. Real recordings may contain 
personal information, requiring additional review of permissions, retention, provider terms and relevant Turkish 
personal data protection requirements (KVKK) [15]. The prototype is not represented as production-certified or 
legally compliant.
3.6. Global Software Control
CallLens uses a request-driven control mechanism for interactive operations and a queue-based background 
processing mechanism for long-running speech processing and AI evaluation tasks. The FastAPI backend 
coordinates subsystem communication and enforces application-wide business rules.
1. Request Initiation and Control Flow
React initiates API requests, which FastAPI authenticates, authorizes and validates before applying business 
logic. Viewing calls, managing questions, correcting answers, adding notes and retrieving performance are 
interactive operations. Long-running speech processing and AI evaluation are delegated to a background 
worker.
2. Background Processing and Task Queue
When a valid call is uploaded, the backend stores call metadata, audio and a retained question snapshot before 
creating a persistent Firestore task. The worker executes speech diarization and Turkish transcription, validates 
and stores a speaker-labeled transcript, interprets speaker roles, performs question-based evaluation if roles 
are established, and validates, stores and scores results. The speaker-role interpretation and question-based 
evaluation are performed by the worker through the AI Evaluation Subsystem. Unresolved roles enter Role 
Review without evaluation; the retained transcript and questions are reused after review.
3. Concurrency and Synchronization
Only one active call-processing task is allowed across the application. Additional tasks remain Pending. 
Firestore maintains task states and coordinates execution. The worker uses transactional acquisition of the 
processing slot to prevent simultaneous ownership, with ownership and execution-state information for 
interrupted-task recovery. Ordinary interactive requests remain responsive.
4. Retry and Failure Recovery
On speech or AI evaluation failure, the call enters Failed with an error category. The reviewer may retry the 
saved call without duplicating its record. Successfully saved intermediate results are reused; if transcription 
succeeded but evaluation failed, retry can resume from evaluation.
5. Consistency During Corrections
Each call maintains a role revision. Confirming role correction advances revision, invalidates prior evaluation 
and associated reviewer decisions, and schedules reevaluation with the retained snapshot. Before applying 
results, the backend checks current role revision and task identity. Outdated results are rejected; reviewer 
answer corrections are validated against the current evaluation.
6. Concurrent Deletion and Processing
A confirmed deletion moves a call to Deleting, blocks normal access, invalidates tasks and immediately 
excludes it from performance. Associated content is removed; incomplete deletion remains Deleting until 
controlled retry succeeds. Late results cannot restore prior content.
CallLens — System Design Document
18


7. Subsystem Coordination
FastAPI centrally coordinates application operations, a dedicated worker performs intensive processing, and 
Firebase maintains persistent data and task states. Subsystem interfaces validate results before they affect 
current application state. This supports asynchronous processing, safe retries and consistency.
3.7. Boundary Conditions
The boundary conditions of CallLens define behavior during startup, shutdown, and exceptional situations. The 
design aims to preserve data consistency, protect company information, and support recovery from interrupted 
processing operations.
1. System Startup
During startup, local FastAPI loads configuration, initializes Firebase connections and prepares services. The 
worker checks Firestore for pending or interrupted tasks and resumes eligible processing using saved states 
and intermediate results while maintaining the single-active-task restriction. Reviewers must authenticate 
through React before accessing protected resources.
2. System Shutdown
When the local application or development computer shuts down, FastAPI and the worker stop. Successfully 
stored records, audio, transcripts, evaluations, notes and task information persist in Firebase. Interrupted tasks 
can be identified and recovered after restart. External operations may not stop immediately or resume at an 
exact execution point; saved intermediates are reused where possible.
3. Error Handling and Recovery
Authentication and authorization failures: Unauthorized requests are rejected without exposing company data.
Invalid uploads: Unsupported formats, missing required information, and over-limit recordings are rejected 
before processing.
Speech-processing failures: Call enters Failed with a retryable error.
Unresolved speaker roles: Call enters Role Review without evaluation or score.
AI evaluation failures: Malformed, incomplete, or failed responses produce controlled errors; saved stages are 
retained.
Data storage failures: Incomplete writes are not reported as successful.
Incomplete deletion: Call remains inaccessible in Deleting until removal succeeds.
Outdated processing responses: Invalidated tasks and older role revisions are rejected.
4. Recovery Limitations
CallLens relies on persistent storage and controlled retries for interruptions. The academic prototype does not 
offer application-level backup restoration or guarantee recovery from all infrastructure failures. These boundary 
conditions are consistent with reliability, persistence and security requirements in the RAD [1].
4. Subsystem Services
This section defines services and interfaces provided by the five main CallLens subsystems. These interfaces 
establish communication boundaries and support implementation of Section 3 architecture. Service names 
represent proposed logical operations; detailed endpoints, request parameters and response schemas will be 
defined during implementation.
4.1. Presentation Subsystem Services
The React-based Presentation Subsystem provides user interaction and consumes FastAPI application 
services. It does not directly modify protected database records or execute authorization or scoring.
CallLens — System Design Document
19


Service
Description
Authentication Interface
Presents sign-in and sign-out controls.
Call Management Interface
Supports call upload, listing, inspection, retry and deletion requests.
Question Management Interface
Supports adding, editing and viewing company-specific questions.
Evaluation Review Interface
Displays evaluations and supports answer and speaker-role corrections.
Notes Interface
Supports viewing and adding general call notes.
Performance Interface
Displays representative performance and charts.
4.2. Application and Business Logic Subsystem Services
FastAPI exposes these operations to the Presentation Subsystem and coordinates internal processing. 
Protected operations enforce company authorization and business rules.
Service
Description
authenticateRequest()
Validates credentials and establishes authorized company context.
manageQuestions()
Creates and edits company-specific questions and versions.
uploadCall()
Validates audio, saves call and question snapshot and schedules processing.
getCallDetails()
Retrieves authorized metadata, transcript, evaluation and related information.
manageProcessingTask()
Coordinates task creation, execution states and retries.
updateSpeakerRoles()
Applies confirmed role changes and invalidates previous evaluations.
saveReviewerDecision()
Preserves original AI results while saving answer confirmations or corrections.
calculateScore()
Calculates original and current scores under RAD business rules.
manageNotes()
Retrieves and creates general notes.
getRepresentativePerformance()
Calculates performance from eligible current Final evaluations.
deleteCall()
Coordinates authorized deletion of call and associated content.
4.3. Speech Processing Subsystem Services
The local worker returns validated transcript data or structured processing errors to the backend.
Service
Description
processAudio()
Coordinates speech processing for a supported recording.
diarizeSpeakers()
Identifies speaker-specific segments using pyannote.
transcribeAudio()
Converts Turkish speech to text using Groq Whisper API and/or local mlx-whisper.
generateTranscript()
Combines diarization and ASR into speaker-labeled segments.
validateTranscript()
Verifies transcript structure and the two-to-four-speaker-label constraint.
4.4. AI Evaluation Subsystem Services
The Gemini integration provides validated results to FastAPI and does not calculate scores or override reviewer 
decisions.
CallLens — System Design Document
20


Service
Description
interpretSpeakerRoles()
Proposes customer and representative roles from speaker-labeled transcripts.
evaluateQuestions()
Evaluates retained questions with Yes/No or unresolved results.
generateExplanations()
Obtains explanations and relevant transcript evidence.
validateAIResponse()
Validates structure and completeness of model responses.
4.5. Data Management Subsystem Services
Services are accessed through backend-controlled data access and cannot bypass company authorization.
Service
Description
verifyAuthenticationToken()
Validates Firebase Authentication tokens.
getReviewerCompany()
Retrieves trusted company association for authenticated reviewer.
saveRecord()
Persists authorized structured records in Cloud Firestore.
retrieveRecord()
Retrieves records through controlled data access.
updateRecord()
Updates records, task states and reviewer decisions.
manageTaskState()
Persists and retrieves background task information.
storeAudio()
Stores recordings on local disk under backend/storage/audio/.
retrieveAudio()
Retrieves protected audio for authorized operations via the backend.
deleteCallData()
Removes call-associated data and recordings.
4.6. Interface Coordination
The Application and Business Logic Subsystem acts as the central coordinator of CallLens. The Presentation 
Subsystem communicates with it through defined API interfaces. The backend uses Data Management for 
authentication and persistence, delegates audio processing to Speech Processing, and invokes AI Evaluation 
for role interpretation and question evaluation.
All externally generated results are validated before storage or scoring. Interfaces also support controlled 
retries, revision checks and safe deletion. These services define the logical interfaces represented in the UML 
component diagrams.
5. References
[1] Gökaygur, V., & Yılgın, E. (2026). CallLens: AI-Assisted Quality Evaluation of Turkish Customer Service 
Calls — Requirements Analysis Document (RAD). Işık University, COMP/SOFT 4902/4912 Graduation Design 
Project.
[2] Işık University. (n.d.). SDD Template for COMP/SOFT 4902/4912 — System Design Document. Graduation 
Design Project, course material.
[3] Işık University. (n.d.). Ch6: System Design: Decomposing the System. Course lecture slides based on 
Bruegge and Dutoit.
[4] Bruegge, B., & Dutoit, A. H. (2010). Object-Oriented Software Engineering Using UML, Patterns, and Java 
(3rd ed.). Prentice Hall.
[5] Object Management Group. (2017). OMG Unified Modeling Language (UML), Version 2.5.1. 
https://www.omg.org/spec/UML/2.5.1 Accessed on 31 October 2026.
[6] React. (n.d.). React Documentation. https://react.dev/ Accessed on 31 October 2026.
CallLens — System Design Document
21


[7] FastAPI. (n.d.). FastAPI Documentation. https://fastapi.tiangolo.com/ Accessed on 31 October 2026.
[8] Google Firebase. (n.d.). Firebase Documentation. https://firebase.google.com/docs Accessed on 31 October 
2026.
[9] Google Cloud. (n.d.). Cloud Firestore Documentation. https://firebase.google.com/docs/firestore Accessed 
on 31 October 2026.
[10] Google Firebase. (n.d.). Firebase Authentication Documentation. https://firebase.google.com/docs/auth 
Accessed on 31 October 2026.
[11] Google Firebase. (n.d.). Cloud Storage for Firebase Documentation. 
https://firebase.google.com/docs/storage Accessed on 31 October 2026.
[12] OpenAI. (n.d.). Whisper: Robust Speech Recognition via Large-Scale Weak Supervision. Official repository. 
https://github.com/openai/whisper Accessed on 31 October 2026.
[13] pyannote. (n.d.). pyannote.audio: Speaker Diarization Toolkit. Official repository. 
https://github.com/pyannote/pyannote-audio Accessed on 31 October 2026.
[14] Google AI for Developers. (n.d.). Gemini API Documentation. https://ai.google.dev/api Accessed on 31 
October 2026.
[15] Republic of Türkiye. (2016). Personal Data Protection Law (Law No. 6698). Official Gazette No. 29677, 7 
April 2016. Personal Data Protection Authority. https://www.kvkk.gov.tr/ Accessed on 31 October 2026.
CallLens — System Design Document
22
