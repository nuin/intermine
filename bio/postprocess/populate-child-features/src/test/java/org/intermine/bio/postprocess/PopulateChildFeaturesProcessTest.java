package org.intermine.bio.postprocess;

/*
 * Copyright (C) 2002-2026 FlyMine
 *
 * This code may be freely distributed and modified under the
 * terms of the GNU Lesser General Public Licence.  This should
 * be distributed with the code.  See the LICENSE file for more
 * information or http://www.gnu.org/copyleft/lesser.html.
 *
 */

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

import junit.framework.TestCase;

import org.intermine.metadata.ConstraintOp;
import org.intermine.model.InterMineObject;
import org.intermine.model.bio.CDS;
import org.intermine.model.bio.Exon;
import org.intermine.model.bio.Gene;
import org.intermine.model.bio.SOTerm;
import org.intermine.model.bio.SequenceFeature;
import org.intermine.model.bio.UTR;
import org.intermine.objectstore.ObjectStore;
import org.intermine.objectstore.ObjectStoreWriter;
import org.intermine.objectstore.ObjectStoreWriterFactory;
import org.intermine.objectstore.query.BagConstraint;
import org.intermine.objectstore.query.ConstraintSet;
import org.intermine.objectstore.query.Query;
import org.intermine.objectstore.query.QueryClass;
import org.intermine.objectstore.query.QueryField;
import org.intermine.util.DynamicUtil;

/** Tests child relationships against stored biological objects. */
public class PopulateChildFeaturesProcessTest extends TestCase
{
    private ObjectStoreWriter writer;
    private final List<InterMineObject> objects = new ArrayList<>();
    private final Map<String, SOTerm> terms = new HashMap<>();
    private final Set<Integer> parents = new HashSet<>();

    @Override
    protected void setUp() throws Exception {
        writer = ObjectStoreWriterFactory.getObjectStoreWriter("osw.bio-test");
    }

    @Override
    protected void tearDown() throws Exception {
        try {
            if (writer.isInTransaction()) {
                writer.abortTransaction();
            }
            writer.beginTransaction();
            for (InterMineObject object : objects) {
                if (object.getId() != null) {
                    writer.delete(object);
                }
            }
            writer.commitTransaction();
        } finally {
            writer.close();
        }
    }

    public void testRelationshipsAndRepeatedRun() throws Exception {
        SOTerm geneTerm = term("gene");
        SOTerm exonTerm = term("exon");
        exonTerm.addParents(geneTerm);
        term("utr").addParents(geneTerm);
        term("CDS").addParents(geneTerm);

        Gene gene = feature(Gene.class, geneTerm);
        gene.setPrimaryIdentifier("child-feature-parent");
        Exon exon = feature(Exon.class, exonTerm);
        exon.setGene(gene);
        UTR utr = feature(UTR.class, terms.get("utr"));
        utr.setGene(gene);
        CDS cds = feature(CDS.class, terms.get("CDS"));
        cds.setGene(gene);
        Exon existing = feature(Exon.class, exonTerm);
        gene.addChildFeatures(existing);
        Gene empty = feature(Gene.class, geneTerm);
        Gene unknown = feature(Gene.class, term("unknown_child_feature_test"));
        // The ontology says Gene, but this object lacks Gene's child collections.
        Exon mismatched = feature(Exon.class, geneTerm);
        storeObjects();
        select(gene, empty, unknown, mismatched);

        runProcess();
        assertChildren(gene, exon, utr, cds, existing);
        assertChildren(empty);
        assertChildren(unknown);
        assertChildren(mismatched);
        assertEquals("child-feature-parent", ((Gene) writer.getObjectStore()
            .getObjectById(gene.getId())).getPrimaryIdentifier());
        runProcess();
        assertChildren(gene, exon, utr, cds, existing);
    }

    public void testSharedChildAcrossCollections() throws Exception {
        SOTerm geneTerm = term("gene");
        term("exon").addParents(geneTerm);
        term("CDS").addParents(geneTerm);
        Gene gene = feature(Gene.class, geneTerm);
        SequenceFeature child = (SequenceFeature) DynamicUtil.createObject(
            Set.of(Exon.class, CDS.class));
        child.setFieldValue("gene", gene);
        objects.add(child);
        storeObjects();
        select(gene);

        runProcess();
        assertChildren(gene, child);
    }

    public void testParentsAcrossBatches() throws Exception {
        SOTerm geneTerm = term("gene");
        term("exon").addParents(geneTerm);
        List<Gene> genes = new ArrayList<>();
        List<Exon> exons = new ArrayList<>();
        for (int i = 0; i < 1003; i++) {
            Gene gene = feature(Gene.class, geneTerm);
            Exon exon = feature(Exon.class, null);
            exon.setGene(gene);
            genes.add(gene);
            exons.add(exon);
        }
        storeObjects();
        for (Gene gene : genes) {
            select(gene);
        }
        runProcess();
        for (int i = 0; i < genes.size(); i++) {
            assertChildren(genes.get(i), exons.get(i));
        }
    }

    private SOTerm term(String name) {
        SOTerm term = (SOTerm) DynamicUtil.createObject(Collections.singleton(SOTerm.class));
        term.setName(name);
        terms.put(name, term);
        objects.add(term);
        return term;
    }

    private <T extends SequenceFeature> T feature(Class<T> type, SOTerm term) {
        T feature = type.cast(DynamicUtil.createObject(Collections.singleton(type)));
        feature.setSequenceOntologyTerm(term);
        objects.add(feature);
        return feature;
    }

    private void storeObjects() throws Exception {
        writer.beginTransaction();
        for (InterMineObject object : objects) {
            writer.store(object);
        }
        writer.commitTransaction();
    }

    private void select(SequenceFeature... features) {
        for (SequenceFeature feature : features) {
            parents.add(feature.getId());
        }
    }

    private void assertChildren(SequenceFeature parent, SequenceFeature... children)
        throws Exception {
        writer.getObjectStore().flushObjectById();
        SequenceFeature stored = (SequenceFeature) writer.getObjectStore()
            .getObjectById(parent.getId());
        Set<Integer> expected = new HashSet<>();
        for (SequenceFeature child : children) {
            expected.add(child.getId());
        }
        Set<Integer> actual = new HashSet<>();
        for (SequenceFeature child : stored.getChildFeatures()) {
            actual.add(child.getId());
        }
        assertEquals(expected, actual);
        assertEquals(expected.size(), stored.getChildFeatures().size());
    }

    private void runProcess() throws Exception {
        new PopulateChildFeaturesProcess(writer) {
            @Override
            protected Map<String, SOTerm> populateSOTermMap(ObjectStore os) {
                return terms;
            }

            @Override
            protected Query getAllParents() {
                Query query = super.getAllParents();
                ConstraintSet constraints = new ConstraintSet(ConstraintOp.AND);
                constraints.addConstraint(query.getConstraint());
                constraints.addConstraint(new BagConstraint(new QueryField(
                    (QueryClass) query.getSelect().get(0), "id"), ConstraintOp.IN, parents));
                query.setConstraint(constraints);
                return query;
            }
        }.postProcess();
    }
}
