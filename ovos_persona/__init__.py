import copy
import importlib
import json
import os
import threading
from os.path import join, dirname, expanduser, isdir
from pathlib import Path
from typing import Optional, Dict, List, Union, Iterable

from ovos_bus_client import Session
from ovos_bus_client.client import MessageBusClient
from ovos_bus_client.message import Message, dig_for_message
from ovos_bus_client.session import SessionManager
from ovos_bus_client.util import get_message_lang
from ovos_config.config import Configuration
from ovos_config.locations import get_xdg_config_save_path
from ovos_config.meta import get_xdg_base
from ovos_plugin_manager.persona import find_persona_plugins
from ovos_plugin_manager.solvers import find_question_solver_plugins
from ovos_plugin_manager.templates.agents import MessageRole, AgentMessage, AgentContextManager
from ovos_plugin_manager.templates.pipeline import ConfidenceMatcherPipeline, IntentHandlerMatch
from ovos_plugin_manager.agents import load_memory_plugin
from ovos_utils.fakebus import FakeBus
from ovos_utils.list_utils import flatten_list
from ovos_utils.log import LOG
from ovos_utils.parse import match_all, MatchStrategy
from ovos_utils.xdg_utils import xdg_data_home
from ovos_spec_tools import closest_lang, expand, read_resource_file, standardize_lang
from ovos_workshop.app import OVOSAbstractApplication

from ovos_persona.markup import strip_markup, strip_markup_stream
from ovos_persona.memory import BasicShortTermMemory
from ovos_persona.solvers import QuestionSolversService, get_utterance_handler_plugins

try:
    from ovos_plugin_manager.solvers import find_chat_solver_plugins
except ImportError:
    def find_chat_solver_plugins():
        return {}
try:
    from ovos_padatious import IntentContainer
    IS_PADATIOUS = True
except ImportError:
    from padacioso import IntentContainer
    IS_PADATIOUS = False
    LOG.warning("'padatious' not installed, using 'padacioso' for Persona intents")


class Persona:
    def __init__(self, name, config, blacklist=None):
        blacklist = blacklist or []
        self.name = name
        self.config = config

        memory_plugin = self.config.get("memory_module", "ovos-agents-short-term-memory-plugin")
        memory_class = load_memory_plugin(memory_plugin) if memory_plugin else None
        # Installing a missing plugin should not need a restart. Remember what
        # was asked for, so the next question can pick it up.
        self._memory_plugin = memory_plugin if memory_class is None else None
        self._memory_lock = threading.Lock()
        if memory_class is None:
            if memory_plugin:
                LOG.warning(f"memory plugin '{memory_plugin}' not available; short-term memory disabled")
            self.memory = None
        else:
            # pass the persona's per-plugin config block (keyed by plugin name),
            # mirroring how solver configs are resolved below
            self.memory = memory_class(config=self.config.get(memory_plugin) or {})

        plugin_order = config.get("handlers") or config.get("solvers") or []
        if not plugin_order:
            raise ValueError("personas must have at least 1 utterance handler")

        plugs = {p: {"enabled": True} for p in plugin_order}
        for plug_name in get_utterance_handler_plugins().keys():
            if plug_name not in plugin_order or plug_name in blacklist:
                plugs[plug_name] = {"enabled": False}
            else:
                plugs[plug_name] = config.get(plug_name) or {"enabled": True}

        self.solvers = QuestionSolversService(config=plugs, sort_order=plugin_order)

    def __repr__(self):
        return f"Persona({self.name}:{list(self.solvers.loaded_modules.keys())})"

    def _load_missing_memory_plugin(self) -> None:
        """Look again for a memory plugin that was missing at startup.

        Runs for each question until the plugin is found, so installing it takes
        effect on the next question without a restart. Until then every question
        pays for one entry-point scan and logs one warning, which keeps the log
        pointing at the problem while someone is using the persona.

        Only one caller loads at a time, so concurrent questions never build two
        instances (the second would replace the first and lose what it
        recorded); the others do not wait for it and are answered without
        memory. A plugin whose constructor raises is logged and tried again on
        the next question; the question is answered without memory rather than
        failed.

        Adoption writes nothing itself: ``remember`` records the whole exchange,
        question and answer together, once the answer completes, so the question
        that triggered the adoption is recorded by that call and not twice.
        """
        # Non-blocking: the lock only has to stop a second instance being
        # built. Waiting on it would hold every other question for this persona
        # behind a plugin lookup and a constructor that may do network or disk
        # I/O. A question that finds it taken is answered without memory, as it
        # would have been a moment earlier, and the next one uses the memory.
        if not self._memory_lock.acquire(blocking=False):
            return
        try:
            if self.memory is not None or not self._memory_plugin:
                return  # another request finished the job
            # a package installed after startup is invisible to cached finders
            importlib.invalidate_caches()
            name = self._memory_plugin
            memory_class = load_memory_plugin(name)
            if memory_class is None:
                return
            try:
                memory = memory_class(config=self.config.get(name) or {})
            except Exception as error:  # a broken plugin must not break the answer
                LOG.warning(f"memory plugin '{name}' failed to start ({error!r}); memory stays disabled")
                return
            self.memory = memory
            self._memory_plugin = None
            LOG.info(f"memory plugin '{name}' is now available; memory enabled")
        finally:
            self._memory_lock.release()

    def get_messages(self, utterance: str, sess: Session) -> List[AgentMessage]:
        """The context for ``utterance``: from memory when there is one.

        A memory plugin missing at startup is looked for again here (see
        ``_load_missing_memory_plugin``).

        Args:
            utterance: the question being answered.
            sess: its session.

        Returns:
            The messages handed to the solvers.
        """
        if self.memory is None and self._memory_plugin:
            self._load_missing_memory_plugin()
        if self.memory is None:
            return [AgentMessage(MessageRole.USER, utterance)]
        return self.memory.build_conversation_context(utterance, sess.session_id)

    def remember(self, utterance: str, answer: str, sess: Session) -> None:
        """Record one whole exchange in the memory of ``sess.session_id``."""
        if self.memory is None:
            return
        self.memory.update_history(
            [AgentMessage(MessageRole.USER, utterance),
             AgentMessage(MessageRole.ASSISTANT, answer)],
            sess.session_id)

    def chat(self, messages: List[AgentMessage], sess: Session,
             lang: Optional[str] = None) -> str:
        return self.solvers.chat_completion(messages,
                                            session_id=sess.session_id,
                                            lang=lang or sess.lang,
                                            units=sess.system_unit)

    def stream(self, messages: List[AgentMessage], sess: Session,
               lang: Optional[str] = None) -> Iterable[str]:
        return self.solvers.stream_completion(messages,
                                              session_id=sess.session_id,
                                              lang=lang or sess.lang,
                                              units=sess.system_unit)


class PersonaService(ConfidenceMatcherPipeline, OVOSAbstractApplication):
    INTENTS = ["ask.intent", "summon.intent", "list_personas.intent", "active_persona.intent"]

    def __init__(self, bus: Optional[Union[MessageBusClient, FakeBus]] = None,
                 config: Optional[Dict] = None):
        """
        Create and initialize the PersonaService, load personas and intent matchers, and register message-bus handlers.
         
        Parameters:
            bus (Optional[MessageBusClient | FakeBus]): Message bus client used for events and IPC. If omitted, a local FakeBus is created.
            config (Optional[dict]): Persona-specific configuration. If omitted, the service reads the "intents.persona" section from global Configuration.
         
        Behavior:
            - Initializes base application and confidence-matching pipeline.
            - Loads personas from configured paths and plugin providers.
            - Loads per-language intent matcher files.
            - Registers message-bus event handlers for persona operations.
            - Initializes runtime state: `active_personas` (per-session active persona), `personas`, `intent_matchers`, `blacklist`, and `_active_sessions`.
        """
        bus = bus or FakeBus()
        config = config or Configuration().get("intents", {}).get("persona", {})
        # the pipeline loader passes the device section as ``config``; any other
        # dict comes from an embedder and is not tied to the device configuration
        self._follows_device_config = config == self._device_config()
        OVOSAbstractApplication.__init__(self, bus=bus, skill_id="persona.openvoiceos",
                                         resources_dir=f"{dirname(__file__)}")
        ConfidenceMatcherPipeline.__init__(self, bus=bus, config=config)
        self.active_personas = {}  # per session_id
        self.personas = {}
        # OVOS-PERSONA-1 §9: a deregistered persona keeps serving the sessions
        # that already use it. A named session is not stored anywhere
        # (OVOS-SESSION-2 §2.2), so remember which persona each one uses.
        self._session_personas: Dict[str, str] = {}  # session_id -> persona_id
        self._retired_personas: Dict[str, Persona] = {}
        self.intent_matchers = {}
        self.blacklist = self.config.get("persona_blacklist") or []
        self.load_personas(self.config.get("personas_path"))
        # OVOS-PIPELINE-1 §8: handler_info makes each dispatched handler emit the
        # framework done-signal (mycroft.skill.handler.complete/.error, keyed by
        # this service's skill_id) so the orchestrator's IntentDispatcher fires
        # the §9.5 ovos.utterance.handled end-marker for persona matches.
        self.add_event('persona:query', self.handle_persona_query,
                       handler_info='mycroft.skill.handler', is_intent=True)
        self.add_event('persona:summon', self.handle_persona_summon,
                       handler_info='mycroft.skill.handler', is_intent=True)
        self.add_event('persona:list', self.handle_persona_list,
                       handler_info='mycroft.skill.handler', is_intent=True)
        self.add_event('persona:check', self.handle_persona_check,
                       handler_info='mycroft.skill.handler', is_intent=True)
        self.add_event('persona:release', self.handle_persona_release,
                       handler_info='mycroft.skill.handler', is_intent=True)
        # OVOS-PERSONA-1 §8.5 out-of-band query / §8.7 discovery (bus-level,
        # outside the pipeline; registered directly on the bus, not as intents)
        self.bus.on("ovos.persona.query", self.handle_oob_query)
        self.bus.on("ovos.persona.list", self.handle_persona_list_request)
        # personas added and removed while running, by another part of the
        # device (e.g. one lent by another device) - kept in memory only
        self.bus.on("ovos.persona.register", self.handle_register_request)
        self.bus.on("ovos.persona.deregister", self.handle_deregister_request)
        self.load_intent_files()
        self._active_sessions = {}

    @classmethod
    def load_resource_files(cls):
        """
        Load intent sample texts from this package's locale resources for configured languages.
        
        For each language in Configuration().get('secondary_langs') plus the primary language (Configuration().get('lang')), locate the package locale directory for that language and collect files whose names match entries in cls.INTENTS. Each matching file is read with `ovos_spec_tools.read_resource_file`, one sample per line, blank and comment lines dropped; doubled braces `{{` / `}}` in samples are collapsed to single `{` / `}`. Missing languages or intent files are skipped.
        
        Returns:
            dict: Mapping from language tag to a dict of intent name -> list of sample strings, i.e. {language: {intent_name: [sample, ...], ...}, ...}.
        """
        intents = {}
        langs = Configuration().get('secondary_langs', []) + [Configuration().get('lang', "en-US")]
        langs = {standardize_lang(l) for l in langs}
        for lang in langs:
            intents[lang] = {}
            locale_root = join(dirname(__file__), "locale")
            match = closest_lang(lang, [d for d in os.listdir(locale_root)
                                        if isdir(join(locale_root, d))])
            locale_folder = join(locale_root, match) if match else None
            if locale_folder is not None:
                for f in os.listdir(locale_folder):
                    path = join(locale_folder, f)
                    if f in cls.INTENTS:
                        samples = read_resource_file(Path(path))
                        intents[lang][f] = [s.replace("{{", "{").replace("}}", "}")
                                            for s in samples]
        return intents

    def load_intent_files(self):
        # TODO - make intent backend configurable, padatious is not a good choice...
        """
        Load and prepare intent matchers for each configured language and register persona intent samples.

        Builds a per-language IntentContainer (using a cache directory when applicable), registers intent samples sourced from locale/resource files, and trains or instantiates matchers when the configured backend requires it. Skips training for known problematic language/intent combinations and logs failures for individual intent registrations.

        Side effects:
        - Populates and updates self.intent_matchers with initialized IntentContainer instances keyed by language tag.
        - Reads intent samples via self.load_resource_files().
        - Uses the configured intent cache directory for backends that support disk caching.
        """
        intent_cache = expanduser(self.config.get('intent_cache') or
                                  f"{xdg_data_home()}/{get_xdg_base()}/intent_cache")
        intent_files = self.load_resource_files()
        for lang, intent_data in intent_files.items():
            lang = standardize_lang(lang)
            self.intent_matchers[lang] = IntentContainer(cache_dir=f"{intent_cache}/{lang}") \
                if IS_PADATIOUS else IntentContainer()
            for intent_name in self.INTENTS:
                if lang in ["ca-ES", "gl-ES"] and intent_name in ["summon.intent", "ask.intent"]:
                    # TODO - training hangs due to too many samples
                    #  skip padatious, use keyword matching for these languages for now
                    continue
                samples = intent_data.get(intent_name) or []
                samples = flatten_list([expand(s) for s in samples])
                if samples:
                    LOG.debug(f"registering Persona intent: {intent_name}")
                    try:
                        self.intent_matchers[lang].add_intent(intent_name, samples)
                    except:
                        LOG.error(f"Failed to train persona intent ({lang}): {intent_name}")

            if IS_PADATIOUS:
                self.intent_matchers[lang].instantiate_from_disk()
                self.intent_matchers[lang].train()

    @staticmethod
    def _device_config() -> Dict:
        """The persona section of the device configuration, as it is right now."""
        intents = Configuration().get("intents") or {}
        return intents.get("ovos-persona-pipeline-plugin") or intents.get("persona") or {}

    @property
    def default_persona(self) -> Optional[str]:
        """
        Determine the default persona name for this service.
        
        If a `default_persona` is configured, returns the best-matching loaded persona name. If no configuration is present but personas are loaded, returns the first loaded persona name. Returns `None` when no persona can be resolved.

        A service that runs on the device configuration reads the option each time, so a change applies without a restart.
        
        Returns:
            Optional[str]: The resolved persona name, or `None` if no personas are available.
        """
        config = self._device_config() if self._follows_device_config else self.config
        persona = config.get("default_persona")
        if persona: # match config against loaded personas
            persona = self.match_persona(persona)
        elif self.personas:
            persona = list(self.personas.keys())[0]
        return persona

    def get_active_persona(self, message, include_default=True) -> Optional[str]:
        """
        Determine the active persona for the given message/session following priority rules.

        Per OVOS-PERSONA-1 §3, the active persona is **session-resident**: it lives
        in ``session.persona_id`` and is carried unchanged across derivations and
        utterances of the same session. This method reads that field as the
        authoritative source. The in-memory ``active_personas`` dict is kept only as
        a best-effort cache for the single-orchestrator case and is consulted after
        the session field.

        Checks, in order: an explicitly requested persona in message.data, the
        session-resident ``persona_id``, the legacy in-memory ``active_personas``
        cache, and (when include_default) the configured default persona.

        Parameters:
            message: The incoming message object containing session/context data.
            include_default (bool): If True, allow falling back to the configured
                default persona.

        Returns:
            Optional[str]: The resolved persona name if one is found, `None` otherwise.
        """
        sess = SessionManager.get(message)
        # prioritize explicitly requested persona via message.data (eg, summon intent)
        if message and message.data.get("persona"):
            persona = message.data["persona"]
            if self._persona_for(persona, sess) is None:
                persona = self.match_persona(persona)
            if persona:
                return persona
        # session-resident persona_id is authoritative (OVOS-PERSONA-1 §3)
        if sess.persona_id:
            return sess.persona_id
        # legacy in-memory cache (single-orchestrator best-effort)
        if sess.session_id in self.active_personas:
            return self.active_personas[sess.session_id]
        # default persona from config
        return self.default_persona if include_default else None

    def _persona_for(self, persona_id: Optional[str], sess: Session) -> Optional[Persona]:
        """
        The persona that serves ``persona_id`` in ``sess``, or ``None``.

        A deregistered persona serves only the sessions that were using it when
        it was deregistered (OVOS-PERSONA-1 §9).
        """
        # one lookup: a deregister on the bus thread can run at any time
        persona = self.personas.get(persona_id)
        if persona is None and self._session_personas.get(sess.session_id) == persona_id:
            persona = self._retired_personas.get(persona_id)
        return persona

    def _track_session(self, sess: Session, persona_id: Optional[str]) -> None:
        """
        Remember that ``sess`` uses ``persona_id``; ``None`` when it uses no persona.

        A persona this service does not serve in ``sess`` is not remembered, so
        a session that starts to carry a deregistered ``persona_id`` is declined.
        A deregistered persona is dropped with the last session that uses it.
        """
        if self._persona_for(persona_id, sess) is not None:
            previous = self._session_personas.get(sess.session_id)
            self._session_personas[sess.session_id] = persona_id
        else:
            previous = self._session_personas.pop(sess.session_id, None)
        if previous in self._retired_personas and \
                previous not in list(self._session_personas.values()):
            self._retired_personas.pop(previous, None)

    @staticmethod
    def _with_persona_id(sess: Session, persona_id: Optional[str]) -> Session:
        """
        Return a copy of the session with ``persona_id`` set (summon) or cleared (release).

        OVOS-PIPELINE-1 §4.2: ``match`` does not change the inbound session; the
        change goes in a fresh snapshot returned in ``updated_session`` (§7.5).
        OVOS-PERSONA-1 §3/§5/§6: the active persona is session-resident; dismiss
        clears it by omission (``None``), never with an empty string
        (SESSION-1 §2.1/§3.4).

        Parameters:
            sess (Session): The inbound session resolved from the message. Not changed.
            persona_id (Optional[str]): The identity to activate, or ``None`` to
                clear (dismiss).

        Returns:
            Session: A deep copy of ``sess`` with ``persona_id`` updated.
        """
        updated = copy.deepcopy(sess)
        updated.persona_id = persona_id or None
        return updated

    def match_persona(self, persona: str):
        """
        Finds the registered persona name that best matches the given input using an exact case-insensitive match first, then partial token-set fuzzy
        matching with whole-name token-set scoring as the tie-break.
        
        Parameters:
            persona (str): Candidate persona name or phrase to match against registered personas.
        
        Returns:
            str or None: The matched persona name if the similarity score is at least 0.7, `None` if the input is empty or no persona meets the threshold.
        """
        if not persona:
            return None
        if persona in self.personas:
            return persona
        names = list(self.personas)
        exact = [n for n in names if n.casefold() == persona.strip().casefold()]
        if exact:
            return exact[0]
        # TODO - make MatchStrategy configurable
        partial = dict(match_all(persona, names,
                                 strategy=MatchStrategy.PARTIAL_TOKEN_SET_RATIO,
                                 ignore_case=True))
        whole = dict(match_all(persona, names,
                               strategy=MatchStrategy.TOKEN_SET_RATIO,
                               ignore_case=True))
        # personas sharing a word tie on the partial score: the whole-name score breaks the tie
        match = max(names, key=lambda n: (partial[n], whole[n]), default=None)
        score = partial.get(match, 0)
        LOG.debug(f"Closest persona: {match} - {score}")
        return match if score >= 0.7 else None

    def load_personas(self, personas_path: Optional[str] = None):
        """
        Discover and register persona definitions from disk and from installed persona plugins into this service.
        
        Scans the provided directory for JSON files (or the XDG config path if None), creates Persona instances for each file found, and registers them under their filename or the JSON's "name" field. Skips personas present in self.blacklist. Errors while loading individual persona files are logged and do not stop processing. Unless the configuration key "ignore_plugin_personas" is true, also loads persona definitions discovered from installed plugin providers, skipping blacklisted names and any persona already loaded from disk.
        
        Parameters:
            personas_path (Optional[str]): Directory to read user-defined persona JSON files from. If None, the XDG config path for "ovos_persona" is used.
        """
        personas_path = personas_path or get_xdg_config_save_path("ovos_persona")
        LOG.info(f"Personas path: {personas_path}")

        # load user defined personas
        os.makedirs(personas_path, exist_ok=True)
        for p in os.listdir(personas_path):
            if not p.endswith(".json"):
                continue
            name = p.replace(".json", "")
            if name in self.blacklist:
                continue
            with open(f"{personas_path}/{p}") as f:
                persona = json.load(f)
            name = persona.get("name", name)
            LOG.info(f"Found persona (user defined): {name}")
            try:
                self.personas[name] = Persona(name, persona)
            except Exception as e:
                LOG.error(f"Failed to load '{name}': {e}")

        # load personas provided by packages
        if self.config.get("ignore_plugin_personas", False):
            return

        for name, persona in find_persona_plugins().items():
            if name in self.blacklist:
                continue
            if name in self.personas:
                LOG.info(f"Ignoring persona (provided via plugin): {name}")
                continue
            LOG.info(f"Found persona (provided via plugin): {name}")
            try:
                self.personas[name] = Persona(name, persona)
            except Exception as e:
                LOG.error(f"Failed to load '{name}': {e}")

    def register_persona(self, name, persona):
        """
        Register or update a persona under the given name using the provided configuration.
        
        Parameters:
            name (str): Identifier for the persona.
            persona (dict): Persona configuration dictionary used to construct the Persona instance.
        """
        self.personas[name] = Persona(name, persona)
        self._retired_personas.pop(name, None)

    def _retire_persona(self, name: str) -> None:
        """Take ``name`` out of the registry; the sessions that use it keep it (OVOS-PERSONA-1 §9)."""
        if name in list(self._session_personas.values()):
            self._retired_personas[name] = self.personas[name]
        self.personas.pop(name, None)

    def deregister_persona(self, name):
        """
        Deregister a persona by name, removing it from the service's registry if found.

        Sessions that use the persona keep it until they dismiss it.
        
        Parameters:
            name (str): Exact or partial persona name to remove; the input will be resolved to a registered persona (fuzzy/case-insensitive match) before removal.
        """
        name = self.match_persona(name) or ""
        if name in self.personas:
            self._retire_persona(name)

    def query(self, utterance: str, persona_id: str, sess: Session = None,
              lang: Optional[str] = None) -> Iterable[str]:
        """
        Stream a persona's answer to ``utterance``, fit to be spoken.

        Parameters:
            utterance (str): the question.
            persona_id (str): a registered persona name, or a deregistered one
                that ``sess`` still uses.
            sess (Session): the session asking; the current one when omitted.
            lang (str): the language of the utterance; the session language when omitted.

        Returns:
            Iterable[str]: the pieces of the answer with their markup removed
            (see ``ovos_persona.markup``). ``Persona.stream`` returns them as
            the handler wrote them.
        """
        sess = sess or SessionManager.get()
        lang = lang or sess.lang
        LOG.debug(f"Persona query ({lang}): {persona_id} - \"{utterance}\"")
        # a deregister on the bus thread can remove it after the caller checked
        persona = self._persona_for(persona_id, sess)
        if persona is None:
            LOG.debug(f"Unsupported persona_id, no answer: {persona_id}")
            return iter(())
        message_history = persona.get_messages(utterance, sess)
        return strip_markup_stream(persona.stream(message_history, sess, lang))

    # Abstract methods
    def match_high(self, utterances: List[str], lang: Optional[str] = None,
                   message: Optional[Message] = None) -> Optional[IntentHandlerMatch]:
        """
        High-priority intent matcher for persona-related utterances.
       
        Analyzes the first utterance (language-normalized) for persona control and query intents. It:
        - Detects a release intent when a session has an active persona and returns a 'persona:release' match.
        - Uses per-language intent matchers to identify persona intents (summon, list, active_persona, ask).
        - Applies the configured minimum intent confidence threshold before accepting a match.
        - For 'summon.intent', returns a 'persona:summon' match when a persona entity is present.
        - For 'list_personas.intent', returns a 'persona:list' match.
        - For 'active_persona.intent', returns a 'persona:check' match.
        - For 'ask.intent', requires both persona and utterance entities and verifies the persona against registered personas via match_persona; returns a 'persona:query' match when verified.
        - If an active persona exists and no explicit persona intent is accepted, delegates to the low-priority matcher to allow persona-scoped handling.
       
        Parameters:
            utterances (List[str]): Candidate user utterances; only the first entry is used for matching.
            lang (Optional[str]): Language tag to use for intent matching; will be standardized if provided.
            message (Optional[Message]): Message object providing session/context (used to detect session active persona).
       
        Returns:
            IntentHandlerMatch or None: An IntentHandlerMatch for handled persona intents (`persona:release`, `persona:summon`, `persona:list`, `persona:check`, `persona:query`) or `None` if no high-priority persona intent was matched.
        """
        if not utterances:
            # same reason as handle_utterance: nothing was said, so there is
            # nothing to match. Every branch below reads utterances[0].
            return None
        lang = lang or self.lang
        lang = standardize_lang(lang)
        sess = SessionManager.get(message)
        active_persona = self.get_active_persona(message, include_default=False)
        self._track_session(sess, active_persona)
        if active_persona and self.voc_match(utterances[0], "Release", lang):
            # OVOS-PERSONA-1 §6: dismiss clears session.persona_id via
            # Match.updated_session
            return IntentHandlerMatch(match_type='persona:release',
                                      match_data={"persona": active_persona},
                                      skill_id="persona.openvoiceos",
                                      utterance=utterances[0],
                                      updated_session=self._with_persona_id(sess, None))

        supported_langs = list(self.intent_matchers.keys())
        matched_lang = closest_lang(lang, supported_langs)
        if matched_lang is not None:
            match = None
            match = match or self.intent_matchers[matched_lang].calc_intent(utterances[0].lower()) or {}
            name = match.name if hasattr(match, "name") else match.get("name")
            conf = match.conf if hasattr(match, "conf") else match.get("conf", 0)
            if conf < self.config.get("min_intent_confidence", 0.6):
                LOG.debug(f"Ignoring low confidence persona intent: {match}")
                name = None
            if name:
                LOG.info(f"Persona intent exact match: {match}")
                entities = match.matches if hasattr(match, "matches") else match.get("entities", {})
                persona = entities.get("persona")
                query = entities.get("utterance")
                if name == "summon.intent" and persona: # if persona name not in match, its a misclassification
                    # OVOS-PERSONA-1 §5: summon sets session.persona_id via
                    # Match.updated_session so the persona is active for
                    # subsequent utterances. Only set it when the named persona
                    # resolves to a loaded identity (§5 unique-identity rule).
                    resolved = self.match_persona(persona)
                    return IntentHandlerMatch(match_type='persona:summon',
                                              match_data={"persona": persona},
                                              skill_id="persona.openvoiceos",
                                              utterance=utterances[0],
                                              updated_session=self._with_persona_id(
                                                  sess, resolved) if resolved else sess)
                elif name == "list_personas.intent":
                    return IntentHandlerMatch(match_type='persona:list',
                                              match_data={"lang": lang},
                                              skill_id="persona.openvoiceos",
                                              utterance=utterances[0])
                elif name == "active_persona.intent":
                    return IntentHandlerMatch(match_type='persona:check',
                                              match_data={"lang": lang},
                                              skill_id="persona.openvoiceos",
                                              utterance=utterances[0])
                elif name == "ask.intent" and persona and query:
                    # if persona name or query not in match, its a misclassification
                    persona = self.match_persona(persona)
                    if persona: # name in intent must match a registered persona
                        return IntentHandlerMatch(match_type='persona:query',
                                                  match_data={"query": query,
                                                              "lang": lang,
                                                              "persona": persona},
                                                  skill_id="persona.openvoiceos",
                                                  utterance=utterances[0])
                    else:
                        LOG.debug("Discarding ask.intent, requested persona doesn't match any registered persona")
                        # TODO - consider matching and reprompting user

            # OVOS-PERSONA-1 §7.1 route 2: active-persona catch-all. No embedded
            # command was detected, so consult session.persona_id.
            if active_persona:
                if self._persona_for(active_persona, sess) is None:
                    # §7.1 MUST: persona_id set to a value this plugin does NOT
                    # support -> return None (let another stage / fallback handle it)
                    LOG.debug(f"Unsupported persona_id, declining: {active_persona}")
                    return None
                # §7.2: an active, supported persona claims every utterance
                LOG.debug(f"Persona is active: {active_persona}")
                return self.match_low(utterances, lang, message)

    def match_medium(self, utterances: List[str], lang: str, message: Message) -> Optional[IntentHandlerMatch]:
        """
        Attempt medium-priority intent matching for persona-related utterances and return a corresponding IntentHandlerMatch when detected.
        
        Normalizes the language tag and checks, in order: (1) if a session has an active persona and the utterance matches a "Release" vocabulary, return a 'persona:release' match; (2) perform an adapt-like heuristic for queries that mention a known persona name and match "ask" + "opinion" or "summon" vocabularies, returning a 'persona:query' or 'persona:summon' match with extracted persona and query data. Matches use the closest supported language available and require both a resolved persona and query where applicable; misclassifications are ignored.
        
        Parameters:
            utterances (List[str]): Candidate utterances (first element is used as the primary input).
            lang (str): Requested language tag or None to use the service default.
            message (Message): The incoming message object (used to resolve session-specific active persona).
        
        Returns:
            IntentHandlerMatch or None: An IntentHandlerMatch for 'persona:release', 'persona:summon', or 'persona:query' when a medium-priority persona intent is found, otherwise None.
        """
        if not utterances:
            # same reason as match_high: nothing was said, so there is nothing
            # to match. Every branch below reads utterances[0].
            return None
        lang = lang or self.lang
        lang = standardize_lang(lang)

        sess = SessionManager.get(message)
        active_persona = self.get_active_persona(message, include_default=False)
        self._track_session(sess, active_persona)
        if active_persona and self.voc_match(utterances[0], "Release", lang):
            # OVOS-PERSONA-1 §6: clear session.persona_id on dismiss
            return IntentHandlerMatch(match_type='persona:release',
                                      match_data={"persona": active_persona},
                                      skill_id="persona.openvoiceos",
                                      utterance=utterances[0],
                                      updated_session=self._with_persona_id(sess, None))

        supported_langs = list(self.intent_matchers.keys())
        matched_lang = closest_lang(lang, supported_langs)
        if matched_lang is not None:
            match = {}
            query = utterances[0].lower()

            # adapt-like matching for querying a persona, the longest name wins
            # so that "oldremotestream" is not read as "remotestream"
            mentioned = max((n for n in list(self.personas) if n.lower() in query),
                            key=len, default=None)
            if mentioned:
                if (self.voc_match(query, "ask", lang=matched_lang) and
                        self.voc_match(query, "opinion", lang=matched_lang)):
                    query = self.remove_voc(query, "ask", lang=matched_lang)
                    query = self.remove_voc(query, "opinion", lang=matched_lang)
                    query = self.remove_voc(query, "persona", lang=matched_lang)
                    match = {"name": "ask.intent",
                             "conf": 0.85,
                             "entities": {"persona": mentioned, "query": query}}

                elif self.voc_match(query, "summon", lang=matched_lang):
                    query = self.remove_voc(query, "summon", lang=matched_lang)
                    query = self.remove_voc(query, "persona", lang=matched_lang)
                    match = {"name": "summon.intent",
                             "conf": 0.85,
                             "entities": {"persona": mentioned, "query": query}}

            name =  match.get("name")

            if name:
                LOG.info(f"Persona intent exact match: {match}")
                entities = match.get("entities", {})
                persona = entities.get("persona")
                query = entities.get("query")
                if name == "summon.intent" and persona:  # if persona name not in match, its a misclassification
                    # OVOS-PERSONA-1 §5: summon sets session.persona_id
                    resolved = self.match_persona(persona)
                    return IntentHandlerMatch(match_type='persona:summon',
                                              match_data={"persona": persona},
                                              skill_id="persona.openvoiceos",
                                              utterance=utterances[0],
                                              updated_session=self._with_persona_id(
                                                  sess, resolved) if resolved else sess)
                elif name == "ask.intent" and persona:  # if persona name not in match, its a misclassification
                    persona = self.match_persona(persona)
                    if persona and query:  # else its a misclassification
                        return IntentHandlerMatch(match_type='persona:query',
                                                  match_data={"lang": lang,
                                                              "persona": persona},
                                                  skill_id="persona.openvoiceos",
                                                  utterance=utterances[0])

    def match_low(self, utterances: List[str], lang: Optional[str] = None,
                  message: Optional[Message] = None) -> Optional[IntentHandlerMatch]:
        """
        Attempt a final fallback match that routes the first utterance to an active or default persona.
          
        If a higher-priority medium match is found, it is returned. Otherwise, this method resolves the session's active persona (or the configured default when allowed) and constructs an IntentHandlerMatch of type "persona:query" containing the first utterance, language, and resolved persona. This match is intended as the last-resort handler in the matching pipeline and only produced when a persona is available (and fallback handling is enabled when necessary).
          
        Parameters:
            utterances (List[str]): Candidate utterances (first element is used for the fallback query).
            lang (Optional[str]): Language tag (e.g., "en-US") used for context resolution.
            message (Optional[Message]): Optional message object used to resolve session-specific active persona.
          
        Returns:
            Optional[IntentHandlerMatch]: An IntentHandlerMatch of type "persona:query" when a fallback persona is resolved, `None` if no persona match or fallback is applicable.
        """
        if not utterances:
            # the last resort still has nothing to answer, and the match it
            # would build reads utterances[0] twice.
            return None
        match = self.match_medium(utterances, lang, message)
        if match:
            return match

        persona = self.get_active_persona(message, include_default=False)
        if persona and persona not in self.personas:
            # §7.1 MUST: an unsupported active persona_id declines the utterance.
            LOG.debug(f"Unsupported persona_id, declining: {persona}")
            return None
        if not persona and self.config.get("handle_fallback"):
            # read default persona from session/config
            persona = self.get_active_persona(message, include_default=True)
            if not persona:
                LOG.error("configured default persona is invalid, can't handle utterance")

        # always matches! use as last resort in pipeline
        if persona:
            return IntentHandlerMatch(match_type='persona:query',
                                      match_data={"utterance": utterances[0],
                                                  "lang": lang,
                                                  "persona": persona},
                                      skill_id="persona.openvoiceos",
                                      utterance=utterances[0])

    # bus events
    def handle_persona_check(self, message: Optional[Message] = None):
        """
        Announces the currently active persona for the message's session.
        
        If a persona is active for the session resolved from `message`, speaks the
        "active_persona" dialog with the persona name; otherwise speaks the
        "no_active_persona" dialog.
        
        Parameters:
            message (Optional[Message]): Message whose session is used to determine the
                active persona. If omitted, resolves without a session-specific message.
        """
        active_persona = self.get_active_persona(message, include_default=False)
        if active_persona:
            self.speak_dialog("active_persona", {"persona": active_persona})
        else:
            self.speak_dialog("no_active_persona")

    def handle_persona_list(self, message: Optional[Message] = None):
        if not self.personas:
            self.speak_dialog("no_personas")
            return

        self.speak_dialog("list_personas")
        for persona in list(self.personas):
            self.speak(persona)

    def handle_persona_query(self, message):
        """
        Handle a persona query message by running the utterance against the resolved active persona and speaking streamed responses.
        
        Processes the incoming message to determine session and language, resolves the target persona (including the configured default), and validates that the persona is loaded. If no personas are available or the resolved persona is unknown, speaks the appropriate dialog and may list available personas. If valid, marks the session as active and iterates the persona's chat responses from chatbox_ask, speaking each non-empty partial result and stopping early if the session is cancelled. If no answer is produced, speaks an error dialog.
        
        Parameters:
            message: MessageBus message object containing at minimum:
                - data["query"]: the question to send to the persona, when the user named the persona in the utterance.
                - data["utterance"]: the user's utterance text, sent to the persona when no query is present.
                - optional data["lang"]: language code to use for the query; falls back to the context, then the session language.
        """
        sess = SessionManager.get(message)
        persona_id = self.get_active_persona(message, include_default=True)
        persona = self._persona_for(persona_id, sess)
        if persona is None:
            if not self.personas:
                self.speak_dialog("no_personas")
                return
            self.speak_dialog("unknown_persona", {"persona": persona_id})
            self.handle_persona_list()
            return

        utt = message.data.get("query") or message.data["utterance"]

        answers = []
        self._active_sessions[sess.session_id] = True
        for ans in self.query(utt, persona_id, sess, get_message_lang(message)):
            if not self._active_sessions[sess.session_id]: # stopped
                LOG.debug(f"Persona stopped: {persona_id}")
                return
            if ans.strip():  # a piece of nothing but markup comes out blank
                self.speak(ans)
                answers.append(ans.strip())
        self._active_sessions[sess.session_id] = False
        if answers:
            try:
                # joined text is cleaned again, as in handle_oob_query
                persona.remember(utt, strip_markup(" ".join(answers)), sess)
            except Exception as e:
                LOG.error(f"Persona {persona_id} could not record the exchange: {e!r}")
        else:
            self.speak_dialog("persona_error", {"persona": persona_id})

    def handle_persona_summon(self, message):
        """
        Activate a persona for the current session based on the incoming message.
        
        If no personas are loaded, speaks the "no_personas" dialog. Otherwise attempts to resolve the requested persona name from message.data["persona"]; if the name does not match a loaded persona, speaks the "unknown_persona" dialog with the provided name. If a matching persona is found, marks it as the active persona for the session, logs the activation, and speaks the "activated_persona" dialog.
        
        Parameters:
            message: Bus message containing at least `data["persona"]` and session information used to scope the activation.
        """
        if not self.personas:
            self.speak_dialog("no_personas")
            return

        sess = SessionManager.get(message)
        persona = message.data["persona"]
        persona = self.match_persona(persona) or persona
        if persona not in self.personas:
            self.speak_dialog("unknown_persona", {"persona": persona})
        else:
            LOG.info(f"Persona enabled: {persona}")
            # session-resident state (OVOS-PERSONA-1 §3); the match phase already
            # set this via updated_session, mirror it here for handler-side
            # session mutation (§8.2) and keep the legacy cache in sync
            sess.persona_id = persona
            self.active_personas[sess.session_id] = persona
            self._track_session(sess, persona)
            self.speak_dialog("activated_persona", {"persona": persona})
            # OVOS-PERSONA-1 §11: best-effort activation broadcast
            self.bus.emit(message.forward("ovos.persona.activated",
                                          {"persona_id": persona,
                                           "session_id": sess.session_id}))

    def handle_persona_release(self, message):
        # NOTE: below never happens, this intent only matches if self.active_persona
        # if for some miracle this handle is called speak dedicated dialog
        """
        Release the currently active persona for the incoming message's session and announce the action.
        
        If a persona is active for the session, announces release via dialog, clears the session's active persona, and logs the release. If no persona is active, announces that no persona is active.
        
        Parameters:
            message: The incoming message object from the message bus (provides session context).
        """
        active_persona = self.get_active_persona(message, include_default=False)
        if not active_persona:
            self.speak_dialog("no_active_persona")
            return
        sess = SessionManager.get(message)
        LOG.info(f"Releasing Persona: {active_persona}  for session: {sess.session_id}")
        self.speak_dialog("release_persona", {"persona": active_persona})
        # clear session-resident state (OVOS-PERSONA-1 §6); the match phase already
        # cleared this via updated_session, mirror it here and drop the legacy cache
        sess.persona_id = None
        if sess.session_id in self.active_personas:
            self.active_personas.pop(sess.session_id)
        self._track_session(sess, None)
        # OVOS-PERSONA-1 §11: best-effort dismiss broadcast
        self.bus.emit(message.forward("ovos.persona.dismissed",
                                      {"persona_id": active_persona,
                                       "session_id": sess.session_id}))

    def shutdown(self) -> None:
        """Take the service off the bus: ovos-core calls only this hook when it replaces a pipeline plugin."""
        self.bus.remove("ovos.persona.query", self.handle_oob_query)
        self.bus.remove("ovos.persona.list", self.handle_persona_list_request)
        self.bus.remove("ovos.persona.register", self.handle_register_request)
        self.bus.remove("ovos.persona.deregister", self.handle_deregister_request)
        self.default_shutdown()  # the handlers of add_event

    def can_stop(self, message: Message) -> bool:
        """
        Whether a stop request should reach this service for the message's session.

        ovos-workshop requires ``can_stop`` of every skill that implements
        ``stop_session``: without it the stop pipeline's ``ovos.stop.ping`` raised
        ``NotImplementedError`` whenever the persona was the active skill, and
        "stop" could not interrupt a persona answer. A persona is stoppable
        exactly while an answer is still streaming for that session -- the state
        ``stop_session`` clears.

        Parameters:
            message (Message): the stop ping; its session is resolved via SessionManager.

        Returns:
            bool: ``True`` while a persona answer is streaming for the session.
        """
        sess = SessionManager.get(message)
        return bool(self._active_sessions.get(sess.session_id))

    def stop_session(self, session: Session):
        # since responses are streaming, this will exit the loop in hanle_persona_query
        """
        Stop any active streaming response loop for the given session.
        
        Marks the session as inactive so ongoing streaming handlers (if any) will exit.
        
        Parameters:
            session (Session): Session whose streaming responses should be stopped; the session's session_id is used.
        
        Returns:
            bool: `True` if a running session was active and was stopped, `False` otherwise.
        """
        if self._active_sessions.get(session.session_id):
            self._active_sessions[session.session_id] = False
            return True
        return False

    # OVOS-PERSONA-1 §8.5 / §8.7 — out-of-band interfaces (bypass the pipeline)
    def handle_oob_query(self, message: Message):
        """
        Answer an out-of-band ``ovos.persona.query`` on ``ovos.persona.answer``.

        OVOS-PERSONA-1 §8.5: a stateless request/response query that bypasses the
        pipeline, dispatch, and the handler-lifecycle trio. The request payload is
        ``{persona_id, utterance}``; the response payload is
        ``{persona_id, utterance, response}``. If ``persona_id`` is not supported,
        the plugin MUST still respond — with ``response=None`` — rather than
        silently drop the request. This MUST NOT mutate ``session.persona_id``.
        """
        persona_id = self.match_persona(message.data.get("persona_id") or "") \
            or message.data.get("persona_id")
        utt = message.data.get("utterance") or ""
        if persona_id not in self.personas:
            LOG.debug(f"OOB query for unsupported persona_id: {persona_id}")
            self.bus.emit(message.reply("ovos.persona.answer",
                                        {"persona_id": message.data.get("persona_id"),
                                         "utterance": utt,
                                         "response": None}))
            return
        sess = SessionManager.get(message)
        # query() yields the answer a sentence at a time, without the space
        # between them: joined with one, or "potatoes.Fry" reaches the asker.
        # Cleaned once more: two clean pieces can make markup together
        answer = strip_markup(" ".join(
            s.strip() for s in self.query(utt, persona_id, sess,
                                          get_message_lang(message))
            if s and s.strip()))
        self.bus.emit(message.reply("ovos.persona.answer",
                                    {"persona_id": persona_id,
                                     "utterance": utt,
                                     "response": answer if answer.strip() else None}))

    def handle_persona_list_request(self, message: Message):
        """
        Answer ``ovos.persona.list`` on ``ovos.persona.list.response`` (§8.7/§11).

        Enumerates the ``persona_id`` values this plugin supports so routing
        skills and UIs can make informed summon decisions. Independent of the
        utterance lifecycle.
        """
        personas = [{"persona_id": name, "name": name}
                    for name in list(self.personas)]
        self.bus.emit(message.reply("ovos.persona.list.response",
                                    {"pipeline_id": self.skill_id,
                                     "personas": personas}))

    def handle_register_request(self, message: Message):
        """
        Register a persona while running: ``ovos.persona.register``
        with ``{persona_id, persona}``, ``persona`` being a persona definition as
        in a persona JSON file. Answered on ``ovos.persona.register.response``
        with ``{persona_id, registered}`` (and ``error`` when it was not).

        Kept in memory only: a persona that should survive a restart belongs in
        the personas folder. A blacklisted ``persona_id`` is refused, as when
        loading. A ``persona_id`` already registered (ignoring case) is refused
        and the persona under that id stays (OVOS-PERSONA-1 §9).
        """
        persona_id = str(message.data.get("persona_id") or "").strip()
        persona = message.data.get("persona")
        error = None
        if not persona_id or not isinstance(persona, dict):
            error = "persona_id and persona are needed"
        elif persona_id.casefold() in (n.casefold() for n in self.blacklist):
            error = "persona_id is blacklisted"
        elif persona_id.casefold() in (n.casefold() for n in list(self.personas)):
            error = "persona_id is already registered"
        else:
            try:
                self.register_persona(persona_id, dict(persona, name=persona_id))
                LOG.info(f"Registered persona: {persona_id}")
            except Exception as e:  # a missing plugin, a bad definition
                LOG.error(f"Failed to register '{persona_id}': {e}")
                error = str(e)
        data = {"persona_id": persona_id, "registered": error is None}
        if error:
            data["error"] = error
        self.bus.emit(message.reply("ovos.persona.register.response", data))

    def handle_deregister_request(self, message: Message):
        """
        Remove a persona while running: ``ovos.persona.deregister`` with
        ``{persona_id}``, answered on ``ovos.persona.deregister.response`` with
        ``{persona_id, deregistered}``.

        Only the persona with exactly that name (ignoring case) is removed: over
        the bus a near match is never good enough to delete. It is not listed and
        cannot be summoned any more. Sessions that have it active are served
        until they dismiss it (OVOS-PERSONA-1 §9).
        """
        persona_id = str(message.data.get("persona_id") or "").strip()
        name = next((n for n in list(self.personas) if n.casefold() == persona_id.casefold()), None)
        if name is not None:
            self._retire_persona(name)
            LOG.info(f"Deregistered persona: {name}")
        self.bus.emit(message.reply("ovos.persona.deregister.response",
                                    {"persona_id": persona_id, "deregistered": name is not None}))


if __name__ == "__main__":
    LOG.set_level("DEBUG")
    b = PersonaService(FakeBus(),
                       config={
                           "default_persona": "ChatBot",
                           "personas_path": "/home/miro/PycharmProjects/HiveMind-rpi-hub/overlays/home/ovos/.config/ovos_persona"})
    print("Personas:", b.personas)

    print(b.match_high(["enable remote llama"]))

#    b.handle_persona_query(Message("", {"utterance": "tell me about yourself"}))
    for ans in b.query("what is the speed of light", b.default_persona):
        print(ans)
    # The speed of light has a value of about 300 million meters per second
    # The telephone was invented by Alexander Graham Bell
    # Stephen William Hawking (8 January 1942 – 14 March 2018) was an English theoretical physicist, cosmologist, and author who, at the time of his death, was director of research at the Centre for Theoretical Cosmology at the University of Cambridge.
    # 42
    # critical error, brain not available
