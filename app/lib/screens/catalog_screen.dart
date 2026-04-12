import 'dart:async';
import 'package:flutter/material.dart';
import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:firebase_storage/firebase_storage.dart';
import 'package:cached_network_image/cached_network_image.dart';
import '../models/bird.dart';
import '../models/sighting.dart';
import '../config/firebase_paths.dart';
import '../utils/string_extensions.dart';
import 'bird_profile_screen.dart';

// ─────────────────────────────────────────────────────────────────────────────
// Catalog Screen — tabbed: Species list + full Gallery
// ─────────────────────────────────────────────────────────────────────────────

class CatalogScreen extends StatelessWidget {
  const CatalogScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return DefaultTabController(
      length: 2,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Bird Catalog', style: TextStyle(fontWeight: FontWeight.bold)),
          backgroundColor: Theme.of(context).primaryColor,
          foregroundColor: Colors.white,
          bottom: const TabBar(
            labelColor: Colors.white,
            unselectedLabelColor: Colors.white70,
            indicatorColor: Colors.white,
            tabs: [
              Tab(icon: Icon(Icons.auto_stories), text: 'Species'),
              Tab(icon: Icon(Icons.photo_library_outlined), text: 'Gallery'),
            ],
          ),
        ),
        body: const TabBarView(
          children: [
            _SpeciesTab(),
            _GalleryTab(),
          ],
        ),
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// Species Tab — existing catalog list behaviour
// ─────────────────────────────────────────────────────────────────────────────

enum _SpeciesSortMode { sightingCount, lastSeen }

class _SpeciesTab extends StatefulWidget {
  const _SpeciesTab();

  @override
  State<_SpeciesTab> createState() => _SpeciesTabState();
}

class _SpeciesTabState extends State<_SpeciesTab> {
  _SpeciesSortMode _sortMode = _SpeciesSortMode.sightingCount;

  Query<Map<String, dynamic>> get _query {
    final col = FirebaseFirestore.instance.collection(Bird.collectionPath);
    return _sortMode == _SpeciesSortMode.sightingCount
        ? col.orderBy('sightingCount', descending: true).limit(100)
        : col.orderBy('lastSeen', descending: true).limit(100);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: Theme.of(context).scaffoldBackgroundColor,
      // Sort toggle lives inside the tab so it doesn't conflict with the Gallery
      appBar: PreferredSize(
        preferredSize: const Size.fromHeight(40),
        child: Container(
          color: Theme.of(context).primaryColor.withValues(alpha: 0.06),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.end,
            children: [
              TextButton.icon(
                onPressed: () => setState(() {
                  _sortMode = _sortMode == _SpeciesSortMode.sightingCount
                      ? _SpeciesSortMode.lastSeen
                      : _SpeciesSortMode.sightingCount;
                }),
                icon: Icon(
                  _sortMode == _SpeciesSortMode.sightingCount
                      ? Icons.access_time
                      : Icons.format_list_numbered,
                  size: 16,
                ),
                label: Text(
                  _sortMode == _SpeciesSortMode.sightingCount
                      ? 'Sort: Count'
                      : 'Sort: Recent',
                  style: const TextStyle(fontSize: 12),
                ),
              ),
              const SizedBox(width: 8),
            ],
          ),
        ),
      ),
      body: StreamBuilder<QuerySnapshot>(
        stream: _query.snapshots(),
        builder: (context, snapshot) {
          if (snapshot.hasError) {
            return Center(child: Text('Error loading catalog: ${snapshot.error}'));
          }
          if (snapshot.connectionState == ConnectionState.waiting) {
            return const Center(child: CircularProgressIndicator());
          }

          final birds = snapshot.data!.docs.map((d) => Bird.fromFirestore(d)).toList();

          if (birds.isEmpty) {
            return Center(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(Icons.auto_stories, size: 72, color: Colors.grey.shade400),
                  const SizedBox(height: 16),
                  const Text('Catalog is empty',
                      style: TextStyle(fontSize: 22, fontWeight: FontWeight.bold)),
                  const SizedBox(height: 8),
                  Text(
                    'Identify a sighting in Activity to add species here.',
                    style: TextStyle(color: Colors.grey.shade600),
                    textAlign: TextAlign.center,
                  ),
                ],
              ),
            );
          }

          return ListView.builder(
            padding: const EdgeInsets.symmetric(vertical: 8, horizontal: 12),
            itemCount: birds.length,
            itemBuilder: (context, index) {
              final bird = birds[index];
              return _BirdCard(
                bird: bird,
                rank: index + 1,
                onTap: () => Navigator.push(
                  context,
                  MaterialPageRoute(builder: (_) => BirdProfileScreen(bird: bird)),
                ),
              );
            },
          );
        },
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// Gallery Tab
// ─────────────────────────────────────────────────────────────────────────────

enum _GallerySortMode { captureNewest, captureOldest, speciesAZ }

class _GalleryTab extends StatefulWidget {
  const _GalleryTab();

  @override
  State<_GalleryTab> createState() => _GalleryTabState();
}

class _GalleryTabState extends State<_GalleryTab> {
  _GallerySortMode _sortMode = _GallerySortMode.captureNewest;

  late final Stream<List<Sighting>> _galleryStream;

  @override
  void initState() {
    super.initState();
    _galleryStream = _buildGalleryStream();
  }

  // ── Stream: merge identified sightings from both collections ────────────

  Stream<List<Sighting>> _buildGalleryStream() {
    final firestore = FirebaseFirestore.instance;
    final controller = StreamController<List<Sighting>>();
    List<Sighting>? latestMotion;
    List<Sighting>? latestSnap;

    void emit() {
      if (latestMotion == null || latestSnap == null) return;
      final all = [...latestMotion!, ...latestSnap!]
          .where((s) => s.imageUrl.isNotEmpty)
          .toList();
      _applySort(all);
      controller.add(all);
    }

    final subMotion = firestore
        .collection(LogPaths.motionCaptures)
        .where('isIdentified', isEqualTo: true)
        .snapshots()
        .listen((snap) {
      latestMotion = snap.docs.map((d) => Sighting.fromFirestore(d)).toList();
      emit();
    }, onError: controller.addError);

    final subSnap = firestore
        .collection(LogPaths.snapshots)
        .where('isIdentified', isEqualTo: true)
        .snapshots()
        .listen((snap) {
      latestSnap = snap.docs.map((d) => Sighting.fromFirestore(d)).toList();
      emit();
    }, onError: controller.addError);

    controller.onCancel = () {
      subMotion.cancel();
      subSnap.cancel();
    };

    return controller.stream;
  }

  void _applySort(List<Sighting> list) {
    switch (_sortMode) {
      case _GallerySortMode.captureNewest:
        list.sort((a, b) => b.timestamp.compareTo(a.timestamp));
      case _GallerySortMode.captureOldest:
        list.sort((a, b) => a.timestamp.compareTo(b.timestamp));
      case _GallerySortMode.speciesAZ:
        list.sort((a, b) => a.speciesName.compareTo(b.speciesName));
    }
  }

  // ── Build ────────────────────────────────────────────────────────────────

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    return StreamBuilder<List<Sighting>>(
      stream: _galleryStream,
      builder: (context, snapshot) {
        final sightings = snapshot.data ?? [];

        // Re-sort when the mode changes without waiting for a new stream event.
        final sorted = [...sightings];
        _applySort(sorted);

        return Column(
          children: [
            // ── Header bar: sort chips ────────────────────────────────────
            Container(
              color: theme.primaryColor.withValues(alpha: 0.06),
              padding: const EdgeInsets.fromLTRB(12, 6, 12, 6),
              child: SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: Row(
                  children: [
                    _SortChip(
                      label: 'Newest',
                      icon: Icons.arrow_downward,
                      selected: _sortMode == _GallerySortMode.captureNewest,
                      onTap: () => setState(() => _sortMode = _GallerySortMode.captureNewest),
                    ),
                    const SizedBox(width: 6),
                    _SortChip(
                      label: 'Oldest',
                      icon: Icons.arrow_upward,
                      selected: _sortMode == _GallerySortMode.captureOldest,
                      onTap: () => setState(() => _sortMode = _GallerySortMode.captureOldest),
                    ),
                    const SizedBox(width: 6),
                    _SortChip(
                      label: 'Species A–Z',
                      icon: Icons.sort_by_alpha,
                      selected: _sortMode == _GallerySortMode.speciesAZ,
                      onTap: () => setState(() => _sortMode = _GallerySortMode.speciesAZ),
                    ),
                  ],
                ),
              ),
            ),

            // ── Loading / empty states ─────────────────────────────────────
            if (snapshot.connectionState == ConnectionState.waiting && sorted.isEmpty)
              const Expanded(child: Center(child: CircularProgressIndicator()))
            else if (sorted.isEmpty)
              Expanded(
                child: Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(Icons.photo_library_outlined, size: 64, color: Colors.grey.shade400),
                      const SizedBox(height: 16),
                      const Text('No identified photos yet',
                          style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
                      const SizedBox(height: 8),
                      Text('Catalog photos in Activity to see them here.',
                          style: TextStyle(color: Colors.grey.shade600)),
                    ],
                  ),
                ),
              )
            else
              // ── Photo count banner ────────────────────────────────────────
              Expanded(
                child: CustomScrollView(
                  slivers: [
                    SliverToBoxAdapter(
                      child: Padding(
                        padding: const EdgeInsets.fromLTRB(14, 8, 14, 4),
                        child: Text(
                          '${sorted.length} identified photo${sorted.length != 1 ? 's' : ''}',
                          style: TextStyle(
                            fontSize: 12,
                            color: Colors.grey.shade600,
                            fontWeight: FontWeight.w500,
                          ),
                        ),
                      ),
                    ),

                    // ── Photo grid ────────────────────────────────────────
                    SliverPadding(
                      padding: const EdgeInsets.fromLTRB(8, 0, 8, 16),
                      sliver: SliverGrid(
                        gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
                          crossAxisCount: 4,
                          crossAxisSpacing: 4,
                          mainAxisSpacing: 4,
                        ),
                        delegate: SliverChildBuilderDelegate(
                          (ctx, i) => _GalleryTile(
                            sighting: sorted[i],
                            onTap: () => _openDetail(context, sorted, i),
                          ),
                          childCount: sorted.length,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
          ],
        );
      },
    );
  }

  void _openDetail(BuildContext context, List<Sighting> sightings, int index) {
    showGeneralDialog(
      context: context,
      barrierColor: Colors.black.withValues(alpha: 0.95),
      barrierDismissible: true,
      barrierLabel: 'Close',
      transitionDuration: const Duration(milliseconds: 250),
      pageBuilder: (ctx, a1, a2) => _GalleryDetailScreen(
        sightings: sightings,
        initialIndex: index,
      ),
      transitionBuilder: (ctx, a1, a2, child) => FadeTransition(
        opacity: a1,
        child: child,
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// Sort chip widget
// ─────────────────────────────────────────────────────────────────────────────

class _SortChip extends StatelessWidget {
  final String label;
  final IconData icon;
  final bool selected;
  final VoidCallback onTap;

  const _SortChip({
    required this.label,
    required this.icon,
    required this.selected,
    required this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    final color = selected
        ? Theme.of(context).primaryColor
        : Colors.grey.shade500;
    return GestureDetector(
      onTap: onTap,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
        decoration: BoxDecoration(
          color: selected
              ? Theme.of(context).primaryColor.withValues(alpha: 0.12)
              : Colors.transparent,
          borderRadius: BorderRadius.circular(20),
          border: Border.all(color: color, width: 1),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, size: 12, color: color),
            const SizedBox(width: 4),
            Text(label, style: TextStyle(fontSize: 11, color: color, fontWeight: FontWeight.w600)),
          ],
        ),
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// Gallery tile
// ─────────────────────────────────────────────────────────────────────────────

class _GalleryTile extends StatelessWidget {
  final Sighting sighting;
  final VoidCallback onTap;

  const _GalleryTile({required this.sighting, required this.onTap});

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: onTap,
      child: Stack(
        fit: StackFit.expand,
        children: [
          CachedNetworkImage(
            imageUrl: sighting.imageUrl,
            fit: BoxFit.cover,
            placeholder: (_, __) => Container(color: Colors.grey.shade200),
            errorWidget: (_, __, ___) =>
                const Icon(Icons.image_not_supported, color: Colors.grey),
          ),
          // Species label at bottom
          Positioned(
            left: 0,
            right: 0,
            bottom: 0,
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 3),
              decoration: BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topCenter,
                  end: Alignment.bottomCenter,
                  colors: [Colors.transparent, Colors.black.withValues(alpha: 0.7)],
                ),
              ),
              child: Text(
                sighting.speciesName,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  color: Colors.white,
                  fontSize: 18,
                  fontWeight: FontWeight.w500,
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// Gallery Detail Screen — swipeable fullscreen viewer
// ─────────────────────────────────────────────────────────────────────────────

class _GalleryDetailScreen extends StatefulWidget {
  final List<Sighting> sightings;
  final int initialIndex;

  const _GalleryDetailScreen({
    required this.sightings,
    required this.initialIndex,
  });

  @override
  State<_GalleryDetailScreen> createState() => _GalleryDetailScreenState();
}

class _GalleryDetailScreenState extends State<_GalleryDetailScreen> {
  late final PageController _pageController;
  late int _index;
  late List<Sighting> _sightings;
  final _transformController = TransformationController();

  @override
  void initState() {
    super.initState();
    _index = widget.initialIndex;
    _sightings = List<Sighting>.from(widget.sightings);
    _pageController = PageController(initialPage: _index);
  }

  @override
  void dispose() {
    _pageController.dispose();
    _transformController.dispose();
    super.dispose();
  }

  Sighting get _current => _sightings[_index];

  // ── Delete ───────────────────────────────────────────────────────────────

  Future<void> _delete() async {
    final s = _current;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete photo?'),
        content: const Text('This permanently removes the photo and its record.'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Cancel'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(ctx, true),
            style: TextButton.styleFrom(foregroundColor: Colors.red),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;

    try {
      final firestore = FirebaseFirestore.instance;
      final col = s.sourceType == 'snapshot' ? LogPaths.snapshots : LogPaths.motionCaptures;
      final batch = firestore.batch();
      batch.delete(firestore.collection(col).doc(s.id));
      if (s.catalogBirdId.isNotEmpty) {
        batch.update(
          firestore.collection(Bird.collectionPath).doc(s.catalogBirdId),
          {'sightingCount': FieldValue.increment(-1)},
        );
      }
      await batch.commit();
      // Best-effort Storage delete
      if (s.storagePath.isNotEmpty) {
        FirebaseStorage.instance.ref(s.storagePath).delete().catchError((_) {});
      }
      if (!mounted) return;
      setState(() {
        _sightings.removeAt(_index);
        if (_sightings.isEmpty) {
          Navigator.pop(context);
          return;
        }
        if (_index >= _sightings.length) {
          _index = _sightings.length - 1;
          _pageController.jumpToPage(_index);
        }
      });
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Delete failed: $e')));
      }
    }
  }

  // ── Move species ─────────────────────────────────────────────────────────

  void _moveSpecies() {
    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (ctx) => _GalleryReassignSheet(
        sighting: _current,
        onReassigned: (newSpeciesName, newBirdId) {
          setState(() {
            final updated = Sighting(
              id: _current.id,
              timestamp: _current.timestamp,
              storagePath: _current.storagePath,
              imageUrl: _current.imageUrl,
              resolution: _current.resolution,
              isIdentified: true,
              catalogBirdId: newBirdId,
              speciesName: newSpeciesName,
              sourceType: _current.sourceType,
            );
            _sightings[_index] = updated;
          });
        },
      ),
    );
  }

  String _formatDate(DateTime dt) {
    const months = ['', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
                    'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    final h = dt.hour.toString().padLeft(2, '0');
    final m = dt.minute.toString().padLeft(2, '0');
    return '${months[dt.month]} ${dt.day}, ${dt.year}  $h:$m';
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final count = _sightings.length;

    return Scaffold(
      backgroundColor: Colors.black,
      body: SafeArea(
        child: Column(
          children: [
            // ── Top bar ──────────────────────────────────────────────────
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
              child: Row(
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(
                          _current.speciesName.isNotEmpty
                              ? _current.speciesName
                              : 'Unknown Species',
                          style: const TextStyle(
                            color: Colors.white,
                            fontSize: 18,
                            fontWeight: FontWeight.bold,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          'Captured ${_formatDate(_current.timestamp)}',
                          style: const TextStyle(color: Colors.white60, fontSize: 11),
                        ),
                      ],
                    ),
                  ),
                  // Move species
                  IconButton(
                    icon: const Icon(Icons.drive_file_move_outlined, color: Colors.white54, size: 20),
                    tooltip: 'Move species',
                    onPressed: _moveSpecies,
                  ),
                  // Delete
                  IconButton(
                    icon: const Icon(Icons.delete_outline, color: Colors.white54, size: 20),
                    tooltip: 'Delete photo',
                    onPressed: _delete,
                  ),
                  // Reset zoom
                  IconButton(
                    icon: const Icon(Icons.zoom_out_map, color: Colors.white54, size: 20),
                    onPressed: () => _transformController.value = Matrix4.identity(),
                  ),
                  // Counter
                  Text(
                    '${_index + 1} / $count',
                    style: const TextStyle(color: Colors.white54, fontSize: 12),
                  ),
                  const SizedBox(width: 4),
                  IconButton(
                    icon: const Icon(Icons.close, color: Colors.white70),
                    onPressed: () => Navigator.pop(context),
                  ),
                ],
              ),
            ),
            const Divider(color: Colors.white12, height: 1),

            // ── Swipeable photo ───────────────────────────────────────────
            Expanded(
              child: PageView.builder(
                controller: _pageController,
                itemCount: count,
                onPageChanged: (i) => setState(() {
                  _index = i;
                  _transformController.value = Matrix4.identity();
                }),
                itemBuilder: (ctx, i) => InteractiveViewer(
                  transformationController: i == _index ? _transformController : null,
                  boundaryMargin: EdgeInsets.zero,
                  minScale: 1.0,
                  maxScale: 5.0,
                  child: CachedNetworkImage(
                    imageUrl: _sightings[i].imageUrl,
                    fit: BoxFit.contain,
                    placeholder: (_, __) => const Center(
                      child: CircularProgressIndicator(color: Colors.white38),
                    ),
                    errorWidget: (_, __, ___) => const Center(
                      child: Icon(Icons.broken_image, color: Colors.white24, size: 72),
                    ),
                  ),
                ),
              ),
            ),

            // ── Bottom bar ────────────────────────────────────────────────
            Container(
              color: Colors.black87,
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  // Prev arrow
                  IconButton(
                    icon: const Icon(Icons.chevron_left),
                    color: _index > 0 ? Colors.white70 : Colors.white24,
                    onPressed: _index > 0
                        ? () => _pageController.previousPage(
                              duration: const Duration(milliseconds: 200),
                              curve: Curves.easeInOut,
                            )
                        : null,
                  ),
                  // Source type badge
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                    decoration: BoxDecoration(
                      color: theme.primaryColor.withValues(alpha: 0.25),
                      borderRadius: BorderRadius.circular(12),
                      border: Border.all(
                          color: theme.primaryColor.withValues(alpha: 0.5)),
                    ),
                    child: Text(
                      _current.sourceType == 'snapshot' ? 'Snapshot' : 'Motion Capture',
                      style: TextStyle(
                          color: theme.primaryColor, fontSize: 11, fontWeight: FontWeight.w600),
                    ),
                  ),
                  // Next arrow
                  IconButton(
                    icon: const Icon(Icons.chevron_right),
                    color: _index < count - 1 ? Colors.white70 : Colors.white24,
                    onPressed: _index < count - 1
                        ? () => _pageController.nextPage(
                              duration: const Duration(milliseconds: 200),
                              curve: Curves.easeInOut,
                            )
                        : null,
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// Gallery Reassign Sheet — move a gallery sighting to a different species
// ─────────────────────────────────────────────────────────────────────────────

class _GalleryReassignSheet extends StatefulWidget {
  final Sighting sighting;
  final void Function(String speciesName, String birdId) onReassigned;

  const _GalleryReassignSheet({
    required this.sighting,
    required this.onReassigned,
  });

  @override
  State<_GalleryReassignSheet> createState() => _GalleryReassignSheetState();
}

class _GalleryReassignSheetState extends State<_GalleryReassignSheet> {
  final _searchController = TextEditingController();
  String _filter = '';
  bool _showNewField = false;
  final _newNameController = TextEditingController();
  bool _isLoading = false;

  @override
  void dispose() {
    _searchController.dispose();
    _newNameController.dispose();
    super.dispose();
  }

  String get _collectionPath => widget.sighting.sourceType == 'snapshot'
      ? LogPaths.snapshots
      : LogPaths.motionCaptures;

  Future<void> _reassign(String newSpeciesName, String newBirdId) async {
    setState(() => _isLoading = true);
    try {
      final firestore = FirebaseFirestore.instance;
      final oldBirdRef = firestore.collection(Bird.collectionPath).doc(widget.sighting.catalogBirdId);
      final newBirdRef = firestore.collection(Bird.collectionPath).doc(newBirdId);
      final sightingRef = firestore.collection(_collectionPath).doc(widget.sighting.id);

      await firestore.runTransaction((txn) async {
        final newSnap = await txn.get(newBirdRef);

        txn.update(oldBirdRef, {'sightingCount': FieldValue.increment(-1)});

        if (newSnap.exists) {
          txn.update(newBirdRef, {
            'sightingCount': FieldValue.increment(1),
            'lastSeen': FieldValue.serverTimestamp(),
          });
        } else {
          txn.set(
            newBirdRef,
            Bird.createNewCatalogEntry(
              speciesName: newSpeciesName,
              imageStoragePath: widget.sighting.imageUrl,
            ),
          );
        }

        txn.update(sightingRef, {
          'catalogBirdId': newBirdId,
          'speciesName': newSpeciesName,
        });
      });

      if (mounted) {
        widget.onReassigned(newSpeciesName, newBirdId);
        Navigator.pop(context);
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Moved to $newSpeciesName')),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Failed: $e')));
        setState(() => _isLoading = false);
      }
    }
  }

  Future<void> _createNew() async {
    final name = _newNameController.text.toTitleCase();
    if (name.isEmpty) {
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('Enter a species name.')));
      return;
    }
    await _reassign(name, name.toSlug());
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    return DraggableScrollableSheet(
      initialChildSize: 0.65,
      minChildSize: 0.4,
      maxChildSize: 0.92,
      expand: false,
      builder: (ctx, scrollController) => Container(
        decoration: BoxDecoration(
          color: Colors.grey.shade900,
          borderRadius: const BorderRadius.vertical(top: Radius.circular(20)),
        ),
        child: Column(
          children: [
            Container(
              margin: const EdgeInsets.symmetric(vertical: 10),
              width: 40,
              height: 4,
              decoration: BoxDecoration(
                color: Colors.white30,
                borderRadius: BorderRadius.circular(2),
              ),
            ),
            const Padding(
              padding: EdgeInsets.symmetric(horizontal: 16),
              child: Text(
                'Move to species',
                style: TextStyle(
                    color: Colors.white, fontSize: 18, fontWeight: FontWeight.bold),
              ),
            ),
            const SizedBox(height: 12),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: TextField(
                controller: _searchController,
                style: const TextStyle(color: Colors.white),
                decoration: InputDecoration(
                  hintText: 'Search species...',
                  hintStyle: const TextStyle(color: Colors.white38),
                  prefixIcon: const Icon(Icons.search, color: Colors.white54),
                  filled: true,
                  fillColor: Colors.grey.shade800,
                  border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(12),
                    borderSide: BorderSide.none,
                  ),
                  suffixIcon: _filter.isNotEmpty
                      ? IconButton(
                          icon: const Icon(Icons.clear, color: Colors.white54),
                          onPressed: () {
                            _searchController.clear();
                            setState(() => _filter = '');
                          },
                        )
                      : null,
                ),
                onChanged: (v) => setState(() => _filter = v.toLowerCase()),
              ),
            ),
            const SizedBox(height: 8),
            Expanded(
              child: StreamBuilder<QuerySnapshot>(
                stream: FirebaseFirestore.instance
                    .collection(Bird.collectionPath)
                    .orderBy('sightingCount', descending: true)
                    .limit(100)
                    .snapshots(),
                builder: (ctx, snap) {
                  if (!snap.hasData) {
                    return const Center(child: CircularProgressIndicator());
                  }
                  final birds = snap.data!.docs
                      .map((d) => Bird.fromFirestore(d))
                      .where((b) =>
                          b.id != widget.sighting.catalogBirdId &&
                          (_filter.isEmpty ||
                              b.commonName.toLowerCase().contains(_filter)))
                      .toList();

                  return ListView.builder(
                    controller: scrollController,
                    padding: const EdgeInsets.symmetric(horizontal: 12),
                    itemCount: birds.length + 1,
                    itemBuilder: (ctx, i) {
                      if (i == birds.length) {
                        return _buildNewSpeciesFooter(theme);
                      }
                      final bird = birds[i];
                      return ListTile(
                        leading: ClipRRect(
                          borderRadius: BorderRadius.circular(6),
                          child: bird.primaryImageUrl.isNotEmpty
                              ? CachedNetworkImage(
                                  imageUrl: bird.primaryImageUrl,
                                  width: 48,
                                  height: 48,
                                  fit: BoxFit.cover,
                                  errorWidget: (_, __, ___) => const Icon(
                                      Icons.pets,
                                      color: Colors.grey,
                                      size: 36),
                                )
                              : const Icon(Icons.pets, color: Colors.grey, size: 36),
                        ),
                        title: Text(bird.commonName,
                            style: const TextStyle(
                                color: Colors.white, fontWeight: FontWeight.w600)),
                        subtitle: Text(
                            '${bird.sightingCount} sighting${bird.sightingCount != 1 ? 's' : ''}',
                            style: const TextStyle(color: Colors.white54, fontSize: 12)),
                        trailing: _isLoading
                            ? const SizedBox(
                                width: 20,
                                height: 20,
                                child: CircularProgressIndicator(strokeWidth: 2))
                            : const Icon(Icons.chevron_right, color: Colors.white38),
                        onTap: _isLoading ? null : () => _reassign(bird.commonName, bird.id),
                        shape: RoundedRectangleBorder(
                            borderRadius: BorderRadius.circular(10)),
                        hoverColor: Colors.white10,
                      );
                    },
                  );
                },
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildNewSpeciesFooter(ThemeData theme) {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 8),
      child: _showNewField
          ? Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _newNameController,
                    style: const TextStyle(color: Colors.white),
                    autofocus: true,
                    decoration: InputDecoration(
                      hintText: 'e.g., American Robin',
                      hintStyle: const TextStyle(color: Colors.white38),
                      filled: true,
                      fillColor: Colors.grey.shade800,
                      border: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(10),
                        borderSide: BorderSide.none,
                      ),
                      contentPadding:
                          const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
                    ),
                    onSubmitted: (_) => _createNew(),
                  ),
                ),
                const SizedBox(width: 8),
                ElevatedButton(
                  onPressed: _isLoading ? null : _createNew,
                  style: ElevatedButton.styleFrom(
                    backgroundColor: theme.primaryColor,
                    foregroundColor: Colors.white,
                    padding:
                        const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
                  ),
                  child: _isLoading
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(
                              strokeWidth: 2, color: Colors.white))
                      : const Text('Create'),
                ),
                IconButton(
                  icon: const Icon(Icons.close, color: Colors.white54),
                  onPressed: () => setState(() => _showNewField = false),
                ),
              ],
            )
          : TextButton.icon(
              onPressed: () => setState(() => _showNewField = true),
              icon: const Icon(Icons.add),
              label: const Text('New species'),
              style: TextButton.styleFrom(foregroundColor: Colors.white70),
            ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// Bird Card (Species tab)
// ─────────────────────────────────────────────────────────────────────────────

class _BirdCard extends StatelessWidget {
  final Bird bird;
  final int rank;
  final VoidCallback onTap;

  const _BirdCard({required this.bird, required this.rank, required this.onTap});

  String _formatDate(DateTime dt) {
    const months = ['', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
                    'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    return '${months[dt.month]} ${dt.day}, ${dt.year}';
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    return Card(
      elevation: 2,
      margin: const EdgeInsets.symmetric(vertical: 6),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Row(
            children: [
              // Rank badge
              Container(
                width: 32,
                height: 32,
                decoration: BoxDecoration(
                  color: rank == 1
                      ? Colors.amber
                      : rank == 2
                          ? Colors.grey.shade400
                          : rank == 3
                              ? Colors.brown.shade300
                              : theme.primaryColor.withValues(alpha: 0.12),
                  shape: BoxShape.circle,
                ),
                child: Center(
                  child: Text(
                    '#$rank',
                    style: TextStyle(
                      fontWeight: FontWeight.bold,
                      fontSize: 11,
                      color: rank <= 3 ? Colors.white : theme.primaryColor,
                    ),
                  ),
                ),
              ),

              const SizedBox(width: 12),

              // Thumbnail
              ClipRRect(
                borderRadius: BorderRadius.circular(8),
                child: bird.primaryImageUrl.isNotEmpty
                    ? CachedNetworkImage(
                        imageUrl: bird.primaryImageUrl,
                        width: 72,
                        height: 72,
                        fit: BoxFit.cover,
                        errorWidget: (_, __, ___) =>
                            const Icon(Icons.pets, size: 48, color: Colors.grey),
                      )
                    : Container(
                        width: 72,
                        height: 72,
                        color: Colors.grey.shade200,
                        child: const Icon(Icons.pets, size: 36, color: Colors.grey),
                      ),
              ),

              const SizedBox(width: 14),

              // Name + stats
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      bird.commonName,
                      style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 16),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      '${bird.sightingCount} sighting${bird.sightingCount != 1 ? 's' : ''}',
                      style: TextStyle(
                          color: theme.primaryColor, fontWeight: FontWeight.w500),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      'First: ${_formatDate(bird.firstSeen)}',
                      style: TextStyle(color: Colors.grey.shade600, fontSize: 12),
                    ),
                    Text(
                      'Last: ${_formatDate(bird.lastSeen)}',
                      style: TextStyle(color: Colors.grey.shade600, fontSize: 12),
                    ),
                  ],
                ),
              ),

              const Icon(Icons.chevron_right, color: Colors.grey),
            ],
          ),
        ),
      ),
    );
  }
}
